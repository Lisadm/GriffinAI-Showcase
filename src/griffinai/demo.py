from __future__ import annotations

from .adapters import ConsolePublisher, DelayedDemoPublisher, DemoTextGenerator, KeywordApproval
from .domain import ContentBrief
from .pipeline import ContentPipeline
from .tracing import InMemoryTraceSink


def main() -> None:
    traces = InMemoryTraceSink()
    delayed = DelayedDemoPublisher("demo-delayed")
    pipeline = ContentPipeline(
        generator=DemoTextGenerator(),
        approval=KeywordApproval(),
        publishers=[ConsolePublisher("demo-immediate"), delayed],
        traces=traces,
        receipt_lookups={delayed.channel: delayed},
    )
    result = pipeline.run(
        ContentBrief(
            topic="Как AI помогает контент-команде",
            audience="владельцы малого бизнеса",
            tone="экспертно и без лишнего пафоса",
        )
    )

    print(f"\nstatus={result.draft.status}")
    for attempt in range(1, 4):
        pipeline.reconcile(result)
        print(f"receipt_check={attempt} status={result.draft.status} sends={delayed.send_count}")
    print(f"publications={len(result.publications)} errors={len(result.errors)}")
    print(f"trace_events={len(traces.events)}")


if __name__ == "__main__":
    main()

