<h1 align="center">RallyMark</h1>
<p align="center"><strong>Spend less time finding the serve. Review every rally at your own pace.</strong></p>
<p align="center">
  <a href="#run-the-demo">Run the demo</a> &nbsp;·&nbsp;
  <a href="docs/how-it-works.md">Illustrated method · 算法图解</a> &nbsp;·&nbsp;
  <a href="docs/paper/RallyMark.pdf">Technical report (PDF)</a> &nbsp;·&nbsp;
  <a href="docs/data/README.md">Evaluation data</a> &nbsp;·&nbsp;
  <a href="https://www.modelscope.ai/models/momoyeyu/rallymark">Model weights</a>
</p>

RallyMark helps table tennis players review a match one rally at a time. Jump to a serve, replay a return, or move straight to the next point. Every marker stays on the original recording, so you can scrub back whenever a start is late or a rally is missing.

The research behind the player studies [Localizing Rallies in Table Tennis Broadcasts with Score-Transition Constraints](docs/paper/submission/README.md). The practical goal is to reduce time spent searching and correcting jumps while preserving the evidence players need to review their decisions.

![RallyMark playing rally 3 of 15 at 00:37, with a 2–0 pre-rally score and a timeline of detected intervals](docs/assets/demo/rally-player.webp)

*Kuai Man vs Nina Mittelham. The selected rally begins at 35.50 s and ends at 40.75 s. The frame shows the exchange at 37.18 s. The source is the WTT Champions Frankfurt 2026 broadcast.*

## From broadcast to rally index

![RallyMark pipeline showing temporal action windows and scoreboard readings on a shared video clock](docs/assets/how-it-works/pipeline.svg)

The FTT detector proposes where play takes place. A scoreboard update helps locate its end. When the games-won counter advances and the point score restarts, RallyMark looks for a break between action proposals to place the game boundary. Inside each game, the points between two reliable scoreboard readings constrain how many separate rallies could have occurred. Isolated action proposals can still recover play while the scoreboard is hidden. [Illustrated walkthrough](docs/how-it-works.md) · [Released detector and training provenance](services/algorithm/vendor/PROVENANCE.md#released-detector)

## What the index covers

Across six development clips totaling **41 min 55 s**, one evaluated configuration marked **10 min 50 s** of footage and covered **87.86%** of annotated rally time. About 72 seconds of annotated play fell outside the marked intervals. A timed study with athletes is needed to measure actual review time saved. [Footage breakdown and review protocol](docs/005-playback-and-system-validation.md#运动员复盘时间)

## Algorithm evaluation

| Question | Evaluation material | Observed result |
| --- | --- | --- |
| What does the score stage add to our fusion? | Six development clips, 121 marked rallies, corrected OCR and fixed shared settings, tIoU ≥ 0.5 | Our protected fusion alone gave 111 TP / 32 FP / 10 FN. Enabling score constraints gave **113 / 8 / 8** (micro-F1 **0.9339**). [Paired ablation](docs/006-score-ablation.md) |
| Can the method separate consecutive games? | Three full broadcasts, 15 games, 12 manually checked changeover windows | **12/12** boundaries fell within their windows. All **15/15** terminal scores agreed with the reference, including seven recovered by scoring rules. |

The clips and full broadcasts above informed method development. The 38-match catalog includes the three full replays. It records sources and annotation coverage. The ablation above compares two RallyMark variants. Independent comparisons with other systems remain open. [Interval evaluation](docs/001-rally-detection.md) · [Full-match evaluation](docs/002-multi-game.md) · [Broadcast catalog](docs/data/datasets/wtt-full-matches/README.md)

## Run the demo

From the repository root, with Python 3, Make, Docker and Compose 2.24.4 or later:

```sh
make setup
make dev
```

Open the application at [localhost:8080/app](http://localhost:8080/app). The development stack uses a simulated worker to exercise upload, job tracking and playback. For model predictions, use the GPU deployment with the published weights. The default upload limits are 2 GB and 60 minutes. [GPU setup and deployment](handbook/operations.md#bootstrap) · [Supported media](handbook/media-ingestion.md)

To review existing predictions on a laptop, pair a source video with its analysis JSON in the web-only player. The deployed `/preview` route serves six example matches when the preview media have been exported. [Local playback](apps/web/LOCAL_REVIEW.md) · [Preview export](handbook/operations.md#gpu-maintenance-and-static-preview)

## Research artifacts

| Resource | Contents |
| --- | --- |
| [Technical report](docs/paper/RallyMark.pdf) · [LaTeX source](docs/paper/) | Method, evaluation protocols, results and limitations |
| [Method contributions](docs/paper/submission/contributions.md) · [Paper narrative](docs/paper/submission/story.md) | Upstream assets, our algorithm, internal ablations and open research questions |
| [Experiments](docs/README.md) · [Evidence index](docs/data/README.md) | Detection and score ablations, inference latency, input encoding and playback measurements |
| [Evaluation tools](scripts/experiments/README.md) | Replay frozen predictions, search postprocessing parameters and export review metadata |
| [Architecture](handbook/architecture.md) · [Operations](handbook/operations.md) | React player, FastAPI business service and independently deployable GPU inference worker |

## Attribution

RallyMark builds on yubodata’s FTT dual-adapter detector and scoreboard OCR release. We developed cross-stream interval fusion, protection for isolated motion proposals, score-constrained fragment handling, game segmentation and an interactive review system. The learned selector is a separate experiment. Source revisions, checkpoint fingerprints and third-party terms are documented alongside the code. [FTT release](https://www.modelscope.ai/models/yubodata/ftt-dual-adapter-tad-ocr-15raw) · [Provenance](services/algorithm/vendor/PROVENANCE.md) · [Apache 2.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
