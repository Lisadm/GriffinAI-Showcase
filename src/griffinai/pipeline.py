from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TypeGuard

from .domain import ContentBrief, Draft, DraftStatus, PendingPublication, PipelineResult, PublishResult
from .ports import ApprovalPolicy, Publisher, ReceiptLookup, TextGenerator, TraceSink


class ContentPipeline:
    """Generate, approve, publish and trace one content job."""

    def __init__(
        self,
        generator: TextGenerator,
        approval: ApprovalPolicy,
        publishers: Iterable[Publisher],
        traces: TraceSink,
        *,
        receipt_lookups: Mapping[str, ReceiptLookup] | None = None,
    ) -> None:
        self._generator = generator
        self._approval = approval
        self._publishers = tuple(publishers)
        if len({p.channel for p in self._publishers}) != len(self._publishers):
            raise ValueError("each channel requires exactly one publisher")
        self._receipt_lookups = dict(receipt_lookups or {})
        self._traces = traces

    def run(self, brief: ContentBrief) -> PipelineResult:
        brief.validate()
        text = self._generator.generate(brief).strip()
        if not text:
            raise ValueError("generator returned empty content")

        draft = Draft(text=text)
        result = PipelineResult(draft=draft)
        self._traces.record(draft.trace_id, "content.generated", draft_id=draft.id)

        if not self._approval.approve(draft):
            draft.status = DraftStatus.REJECTED
            self._traces.record(draft.trace_id, "content.rejected", draft_id=draft.id)
            return result

        draft.status = DraftStatus.APPROVED
        self._traces.record(draft.trace_id, "content.approved", draft_id=draft.id)

        for publisher in self._publishers:
            channel = publisher.channel
            try:
                receipt = publisher.publish(draft)
            except TimeoutError:
                # A timeout does not prove that the remote side did not send.
                receipt = PendingPublication(draft.id)
            except Exception as error:
                result.errors[channel] = str(error)
                self._traces.record(
                    draft.trace_id,
                    "content.publish_failed",
                    channel=channel,
                    error_type=type(error).__name__,
                )
                continue

            if self._is_confirmed(channel, receipt):
                self._confirm(result, receipt)
            else:
                pending_id = (
                    receipt.lookup_id
                    if isinstance(receipt, PendingPublication) and receipt.lookup_id.strip()
                    else draft.id
                )
                result.pending[channel] = PendingPublication(pending_id)
                self._traces.record(draft.trace_id, "content.publish_pending", channel=channel)

        self._update_status(result)
        return result

    def reconcile(self, result: PipelineResult) -> PipelineResult:
        """Read pending deliveries only; this path never calls a publisher."""
        if result.draft.status != DraftStatus.AWAITING_CONFIRMATION:
            return result
        for channel, pending in tuple(result.pending.items()):
            lookup = self._receipt_lookups.get(channel)
            if lookup is None:
                continue
            try:
                receipt = lookup.lookup_receipt(pending.lookup_id)
            except Exception as error:
                self._traces.record(
                    result.draft.trace_id,
                    "content.receipt_lookup_failed",
                    channel=channel,
                    error_type=type(error).__name__,
                )
                continue
            if self._is_confirmed(channel, receipt):
                self._confirm(result, receipt)
                del result.pending[channel]

        self._update_status(result)
        return result

    @staticmethod
    def _is_confirmed(channel: str, receipt: object) -> TypeGuard[PublishResult]:
        return (
            isinstance(receipt, PublishResult)
            and receipt.channel == channel
            and bool(receipt.external_id.strip())
        )

    def _confirm(self, result: PipelineResult, publication: PublishResult) -> None:
        result.publications.append(publication)
        self._traces.record(
            result.draft.trace_id,
            "content.published",
            channel=publication.channel,
            external_id=publication.external_id,
        )

    @staticmethod
    def _update_status(result: PipelineResult) -> None:
        draft = result.draft
        if draft.status in {DraftStatus.GENERATED, DraftStatus.REJECTED}:
            return
        if result.pending:
            draft.status = DraftStatus.AWAITING_CONFIRMATION
        elif result.publications and not result.errors:
            draft.status = DraftStatus.PUBLISHED
        elif result.publications:
            draft.status = DraftStatus.PARTIALLY_PUBLISHED
        else:
            draft.status = DraftStatus.APPROVED
