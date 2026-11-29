<div align="center">

# GriffinAI Showcase

### AI content workflow: generation → approval → publishing → tracing

A sanitized, runnable reference implementation inspired by a production content system.

</div>

## About

GriffinAI automates the path from a content brief to publication across several channels. The production system includes LLM agents, scheduled jobs, Telegram/VK/Instagram integrations, media processing, observability and guarded deployment.

This repository is a deliberately isolated showcase. It demonstrates the architectural core without customer data, production credentials, server configuration or proprietary prompts. It does **not** contain the private production source or its Git history.

## What this demo shows

- dependency-inverted LLM and publisher adapters;
- an explicit human approval boundary;
- separate states for failed, pending and confirmed delivery;
- receipt reconciliation that does not send the publication again;
- partial-failure handling for multi-channel publishing;
- correlated workflow tracing;
- deterministic local adapters that need no API keys;
- focused regression tests for the critical workflow.

## Architecture

```text
Content brief
     │
     ▼
TextGenerator ──► Draft ──► ApprovalPolicy
                                │
                    rejected ◄──┴──► approved
                                      │
                         ┌────────────┼────────────┐
                         ▼            ▼            ▼
                     Telegram         VK       Instagram
                         └────────────┬────────────┘
                                      ▼
                                  TraceSink
```

The core depends on protocols rather than concrete providers. A real LLM, queue or social network can therefore be added as an adapter without changing the orchestration logic.

## Run locally

Python 3.11 or newer is required.

```bash
python -m venv .venv
```

Activate the environment and install the package:

```bash
python -m pip install -e .
python -m griffinai.demo
```

The demo uses deterministic local adapters and never accesses the network.
One simulated channel confirms immediately. The other accepts the send but only
returns a receipt on the second check. Rechecking the confirmed result does not
send or record the publication again:

```text
status=awaiting_confirmation
receipt_check=1 status=awaiting_confirmation sends=1
receipt_check=2 status=published sends=1
receipt_check=3 status=published sends=1
```

An empty or mismatched receipt is not proof of delivery, and a timeout is not
proof of failure. `ReceiptLookup` can only query existing deliveries; the
demo's reconciliation path never invokes `Publisher.publish`.
The demo keeps its checkpoints in memory for one run. It does not promise
exactly-once delivery across restarts or concurrent workers; those cases
would need durable state and provider-specific guarantees.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover successful publishing, human rejection, isolated provider failure, delayed confirmation, timeouts, and ambiguous receipts.

## Repository boundaries

The following are intentionally excluded:

- tokens, passwords, cookies and production `.env` files;
- customer content, analytics, databases and logs;
- server addresses, deployment scripts and infrastructure configuration;
- proprietary prompts and platform-specific reverse engineering;
- generated media and third-party API payloads.

Only placeholders belong in `.env.example`. Never commit a populated `.env` file.

## Production case study

The complete private system additionally implements scheduled content generation, reposting between platforms, large-video delivery through a local Telegram Bot API, execution tracing, health checks and rollback-aware deployment.

See the project in the [AI developer portfolio](https://dim-2id.vercel.app/#work).

## Contact

- Telegram: [@dim_2id](https://t.me/dim_2id)
- Email: [agnilisadm@gmail.com](mailto:agnilisadm@gmail.com)

## License

[MIT](LICENSE)

