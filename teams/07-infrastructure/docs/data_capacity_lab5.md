# Shard count, storage streaming, CPU capacity and cost per million tokens (Lab 5, design task 5, core 2 and 3)

Owner: Pradeep (Team 07), taking over from Smita (no Team 07 PR from her on this as of 29 Nov). Reviewer: Suresh.
Due Wed 2 Dec 2026, 7:00 AM IST. The restart half of design task 5 is [restart_cost_lab5.md](restart_cost_lab5.md);
this file uses its restart node-hours.

Rules (Suresh's review ask, 29 Nov): shards = unique tokens / 2^26, stored as uint32 (4 bytes per id, since the
vocabulary, 131,072, is above 65,535). Inputs: Teams 1 and 2's unique-token totals and Team 1's tokens/s. The price
is an input column with its source (TSAI on #150: no price in the repo).

```
python support/cost/data_capacity.py                       # the defaults below (cleaned supply)
python support/cost/data_capacity.py --raw                 # raw supply
python support/cost/data_capacity.py --indic-b <Team 2> --node-tok-s <main run> --nodes <N> \
    --price <per node-hour> --core-price <per core-hour>
```

## Inputs

| Input | Value | Status | Source |
|---|---|---|---|
| Team 1 unique tokens, non-Indic (16 of 38 packs) | **7,085.2 B** p1536: code 84.3, code-adjacent 10.6, math 219.4, English real 3,664.0, English synthetic 1,900 (model card, other tokenizer), science 1,206.9 | draft | Team 1 #959 (draft, `6aa37abe`), `supply/unique_tokens.md` |
| of which measured on p1536 | 5,185.2 B (without the 1,900 B card-only row) | draft | same |
| Cleaning and dedup keep rate | 0.9794 (sample-v0 drop rates: cleaning 1.97% of documents, #244; dedup) | measured on sample v0 | Team 1 #959, `unique_tokens.md` |
| Team 2 unique tokens, Indic | **pending**: `indic_share_v1.md` says the supply check cannot be made yet; no open PR has a total | missing | Team 2 |
| Tokenize and write, per core | **105,000 tokens/s** (pod worker, every worker busy); one worker alone 373k to 645k on a Mac | measured (F2 stage) | Team 1 #935, `pipeline/f2_full_scale_v1.md` |
| Shard writer tokens/s per core | not measured yet | missing | Team 1 B5 (claimed, no PR) |
| Training tokens/s per GPU | **4,113** wall clock (5,438 inside steps; the gap is evaluations and saves) | measured, **test model** (176 M parameters, eager attention, no compile, 1 GPU) | dry run 2, `05-architecture/results/dryrun2-1234/metrics.jsonl`, 1,221 steps / 4,788 s |
| Node | 1 node, 8 GPUs; 8 x the per-GPU rate (not measured on 8 GPUs) | assumption | Lab 5 brief |
| Restart cost | 0.117 node-hours per unplanned restart, 0.026 per planned stop | measured | [restart_cost_lab5.md](restart_cost_lab5.md) §2 |
| Price per node-hour (training), per core-hour (data prep) | inputs, each with its source | input | TSAI on #150 |

## 1. Shard count and storage (core 2)

| | Cleaned (x 0.9794) | Raw | Measured only, cleaned | + Team 2 Indic |
|---|---|---|---|---|
| Unique tokens | **6,939.2 B** | 7,085.2 B | 5,078.4 B | |
| Shards, 2^26 tokens each | **103,403** | 105,578 | 75,674 | + Indic x 0.9794 / 67,108,864 |
| Stored, uint32 | **27.8 TB** | 28.3 TB | 20.3 TB | + Indic x 0.9794 x 4 bytes |
| One shard | 256 MiB | 256 MiB | 256 MiB | |

Shards hold the cleaned and deduplicated text, so the cleaned column is the plan. The keep rate is from sample v0;
the full-scale rate may differ.

The shard count is a lower bound: the writer never splits a document (Team 1's `check_shard.py`: "within 2^26
tokens, or one document"), so a shard can end before 2^26 tokens. Storage is the unique tokens once. Stage 1's 20T
reads them several times (up to 4 passes), and a repeat is a re-read, not more storage.

Not in the 27.8 TB: the validation shards (Team 1 #952, 38 shards) and the shard manifests, both small next to it,
and the checkpoints, which are a separate store: 2,081 MiB each on the dry-run model, kept by retention (keep 9,
every 10th protected; [restart_cost_lab5.md](restart_cost_lab5.md), [checkpoint_interval.md](checkpoint_interval.md)).

## 2. Storage streaming

| Rate | Tokens/s | Read, uint32 | One shard lasts |
|---|---|---|---|
| Dry run 2, 1 node (8 x 4,113) | 32,904 | 0.13 MB/s | 2,040 s |
| 20T in 60 days (`--run-days 60`) | 3,858,025 | 15.4 MB/s | 17 s (whole run) |
| 20T in 30 days | 7,716,049 | 30.9 MB/s | 9 s (whole run) |

Even at the 30-day rate the read is about 31 MB/s for the whole run, small for S3 or a shared disk. So streaming
shards from the store is enough; there is no need to copy all 28 TB onto every node. Each rank keeps the shard it
reads plus the next one (2 x 256 MiB) on local disk, fetching the next while it reads the current one. A restore
needs only the shard named by the data position in the checkpoint (`next_batch`), not a full copy. The store
decides the peak more than the average:

| Per node, 8 ranks | Size | When |
|---|---|---|
| Start or restore burst | 8 x 256 MiB = **2 GiB at once** | every node at the same moment; N nodes = 2N GiB from the store |
| Local disk for shards | 2 x 8 x 256 MiB = **4 GiB** | current + next shard per rank |

The burst adds to the restore time in restart_cost_lab5.md §2: at the 31 MB/s run rate it would take a minute, so
the store must deliver it much faster than the average. Not measured on our store: request rate and the burst.
This prefetch plan is a proposal; Team 6's loader does not do it today.

## 3. CPU capacity (core 3)

| | Core-hours | On 30 workers (one pod) | On 8 such boxes |
|---|---|---|---|
| Tokenize the raw 7,085.2 B once at 105k tokens/s per core | **18,744** | 26 days | 3.3 days |
| Measured only, raw 5,185.2 B | 13,717 | 19 days | 2.4 days |

This is Team 1's F2 rate. The shard writer's own rate (B5) is not measured yet, so the hours are for one pass of
tokenizing, not tokenizing plus writing.

CPU during training (**estimate, not measured**): the loader only reads and slices uint32 arrays, 31 MB/s for the
whole run at 7.7 M tokens/s, so we expect one loader worker per GPU to be enough. To confirm it, measure loader
time per step and host RAM per rank in the main-run dry run.

## 4. Cost per million tokens

Two costs, both with the price as an input:

**Data prep** (tokenize once): 1e6 / 105,000 / 3600 = **0.00265 core-hours per 1M tokens** x price per core-hour.
For the 7,085.2 B raw supply that is the 18,744 core-hours of section 3.

**Training:**

```
node-hours per 1M tokens = 1e6 / (tokens/s per node x 3600) x (1 + restarts per day x 0.117 / 24)
cost per 1M tokens       = node-hours per 1M tokens x price per node-hour
```

| Throughput | Node-hours per 1M | 20T | Price |
|---|---|---|---|
| Dry run 2 test model, 8 x 4,113 tokens/s per node | 0.00844 | 168,841 node-hours | x your price per node-hour (source: ...) |
| Main run model | pending: Team 6's main-run tokens/s per node | | |

The dry-run row only shows the method. The test model is not the main-run model, so do not plan the main run on
it. Restarts add little: with one unplanned restart a day, node-hours grow by 0.117 / 24 = 0.5%. Evaluations, at
20% of the dry-run wall clock (restart_cost_lab5.md §1), are already in the 4,113 wall-clock rate.

## Still missing

1. Team 2's Indic unique-token total (shards and storage go up by Indic x 0.9794 / 2^26 and x 4 bytes).
2. Team 1's final #959 numbers (draft today), the 1,900 B card-only row on p1536, and the full-scale keep rate.
3. Team 1 B5, the shard writer's tokens/s per core. Section 3 uses the F2 rate until then.
4. The main-run tokens/s per node (Team 6), for the training cost row; the 8-GPU rate (here 8 x one GPU).
5. Prices per node-hour and per core-hour, with their sources.
6. Measured: loader CPU and host RAM per rank, the store's start or restore burst.
