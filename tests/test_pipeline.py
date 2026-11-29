from __future__ import annotations

import unittest

from griffinai.adapters import DelayedDemoPublisher
from griffinai.domain import ContentBrief, Draft, DraftStatus, PublishResult
from griffinai.pipeline import ContentPipeline
from griffinai.tracing import InMemoryTraceSink


class StubGenerator:
    def __init__(self, text: str) -> None:
        self.text = text

    def generate(self, brief: ContentBrief) -> str:
        return self.text


class FixedApproval:
    def __init__(self, approved: bool) -> None:
        self.approved = approved

    def approve(self, draft: object) -> bool:
        return self.approved


class RecordingPublisher:
    def __init__(self, channel: str, *, fail: bool = False) -> None:
        self._channel = channel
        self.fail = fail
        self.calls = 0

    @property
    def channel(self) -> str:
        return self._channel

    def publish(self, draft: object) -> PublishResult:
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider unavailable")
        return PublishResult(self.channel, f"{self.channel}-42")


class ContentPipelineTests(unittest.TestCase):
    def test_approved_content_is_published_and_traced(self) -> None:
        traces = InMemoryTraceSink()
        telegram = RecordingPublisher("telegram")
        pipeline = ContentPipeline(
            StubGenerator("Ready to publish"),
            FixedApproval(True),
            [telegram],
            traces,
        )

        result = pipeline.run(ContentBrief("AI agents", "product teams"))

        self.assertEqual(DraftStatus.PUBLISHED, result.draft.status)
        self.assertEqual(1, telegram.calls)
        self.assertEqual(["content.generated", "content.approved", "content.published"], [e.event for e in traces.events])

    def test_rejected_content_never_reaches_publishers(self) -> None:
        publisher = RecordingPublisher("telegram")
        pipeline = ContentPipeline(
            StubGenerator("Needs review"),
            FixedApproval(False),
            [publisher],
            InMemoryTraceSink(),
        )

        result = pipeline.run(ContentBrief("Draft", "editors"))

        self.assertEqual(DraftStatus.REJECTED, result.draft.status)
        self.assertEqual(0, publisher.calls)

    def test_one_provider_failure_does_not_lose_other_publications(self) -> None:
        pipeline = ContentPipeline(
            StubGenerator("Publish everywhere"),
            FixedApproval(True),
            [RecordingPublisher("telegram"), RecordingPublisher("instagram", fail=True)],
            InMemoryTraceSink(),
        )

        result = pipeline.run(ContentBrief("Release", "customers"))

        self.assertEqual(DraftStatus.PARTIALLY_PUBLISHED, result.draft.status)
        self.assertEqual(["telegram"], [item.channel for item in result.publications])
        self.assertEqual({"instagram": "provider unavailable"}, result.errors)


    def test_delayed_receipt_never_resends_or_duplicates_confirmation(self) -> None:
        publisher = DelayedDemoPublisher("demo")
        traces = InMemoryTraceSink()
        pipeline = ContentPipeline(
            StubGenerator("Approved"), FixedApproval(True), [publisher], traces,
            receipt_lookups={"demo": publisher},
        )
        result = pipeline.run(ContentBrief("Release", "readers"))
        self.assertEqual(DraftStatus.AWAITING_CONFIRMATION, result.draft.status)
        self.assertEqual([], result.publications)

        pipeline.reconcile(result)
        self.assertEqual(DraftStatus.AWAITING_CONFIRMATION, result.draft.status)
        pipeline.reconcile(result)
        self.assertEqual(DraftStatus.PUBLISHED, result.draft.status)
        pipeline.reconcile(result)
        self.assertEqual(1, publisher.send_count)
        self.assertEqual(1, len(result.publications))
        self.assertFalse(result.pending)
        self.assertEqual(1, sum(e.event == "content.published" for e in traces.events))
        self.assertEqual({result.draft.trace_id}, {e.trace_id for e in traces.events})

    def test_timeout_or_ambiguous_receipt_is_not_a_confirmation(self) -> None:
        class UncertainPublisher(RecordingPublisher):
            def __init__(self, response: PublishResult | None) -> None:
                super().__init__("demo")
                self.response = response
                self.lookups = 0

            def publish(self, draft: Draft) -> PublishResult:
                self.calls += 1
                if self.response is None:
                    raise TimeoutError("no definitive receipt")
                return self.response

            def lookup_receipt(self, lookup_id: str) -> PublishResult | None:
                self.lookups += 1
                if self.lookups == 1:
                    raise TimeoutError("receipt lookup unavailable")
                return PublishResult("wrong-channel", "unexpected")

        for response in (None, PublishResult("demo", " "), PublishResult("other", "x")):
            with self.subTest(response=response):
                publisher = UncertainPublisher(response)
                pipeline = ContentPipeline(
                    StubGenerator("Approved"), FixedApproval(True), [publisher], InMemoryTraceSink(),
                    receipt_lookups={"demo": publisher},
                )
                result = pipeline.run(ContentBrief("Release", "readers"))
                self.assertEqual(result.draft.id, result.pending["demo"].lookup_id)
                pipeline.reconcile(result)
                pipeline.reconcile(result)
                self.assertEqual(DraftStatus.AWAITING_CONFIRMATION, result.draft.status)
                self.assertEqual([], result.publications)
                self.assertEqual(2, publisher.lookups)
                self.assertEqual(1, publisher.calls)

    def test_reconciliation_cannot_publish_rejected_content(self) -> None:
        publisher = DelayedDemoPublisher("demo")
        pipeline = ContentPipeline(
            StubGenerator("Reject"), FixedApproval(False), [publisher], InMemoryTraceSink(),
            receipt_lookups={"demo": publisher},
        )
        result = pipeline.run(ContentBrief("Release", "readers"))
        pipeline.reconcile(result)
        self.assertEqual(DraftStatus.REJECTED, result.draft.status)
        self.assertEqual(0, publisher.send_count)
        self.assertFalse(result.pending)


if __name__ == "__main__":
    unittest.main()

