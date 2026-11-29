"""Shard count, storage, streaming rate, CPU capacity and cost per million tokens (Lab 5, design task 5).

In simple words: the shards hold every unique token once, as uint32 (4 bytes per id: the vocabulary, 131,072, is
above 65,535), at most 2^26 tokens per shard. Repeats in training are re-reads, not more storage. The price is an
input (TSAI on #150: no price in the repo), so cost comes out in node-hours and, only if you pass --price, in money.

    python support/cost/data_capacity.py                         # Team 1's draft supply, dry run 2 throughput
    python support/cost/data_capacity.py --indic-b 600 --node-tok-s 250000 --price 20
"""
import argparse
import math

SHARD_TOKENS = 2 ** 26
BYTES_PER_TOKEN = 4          # uint32
STAGE1_TOKENS = 20e12

# Team 1, #959 (draft, head 6aa37abe) supply/unique_tokens.md, p1536 tokens, billions. "card" = model card count,
# other tokenizer, not measured.
TEAM1_SUPPLY_B = {"code": 84.3, "code-adjacent": 10.6, "math": 219.4, "English real (dclm)": 3664.0,
                  "English synthetic (card)": 1900.0, "science": 1206.9}


def capacity(unique_tokens, core_tok_s, node_tok_s, nodes=1, run_days=None, restarts_per_day=0.0,
             restart_node_h=0.117, price=None):
    shards = math.ceil(unique_tokens / SHARD_TOKENS)   # lower bound: the writer never splits a document
    out = {"unique_tokens": unique_tokens, "shards": shards,
           "stored_TB": unique_tokens * BYTES_PER_TOKEN / 1e12,
           "shard_MiB": SHARD_TOKENS * BYTES_PER_TOKEN / 2 ** 20,
           "tokenize_core_h": unique_tokens / core_tok_s / 3600,
           "read_MB_s_per_node": node_tok_s * BYTES_PER_TOKEN / 1e6,
           "s_per_shard_per_node": SHARD_TOKENS / node_tok_s}
    # node-hours per million training tokens; restarts add node-hours per day of run (restart_cost_lab5.md section 2)
    run_h_per_m = 1e6 / (node_tok_s * nodes) / 3600
    out["node_h_per_M"] = nodes * run_h_per_m * (1 + restarts_per_day * restart_node_h / 24)
    out["stage1_node_h"] = out["node_h_per_M"] * STAGE1_TOKENS / 1e6
    out["stage1_days"] = STAGE1_TOKENS / (node_tok_s * nodes) / 86400
    if run_days:
        need = STAGE1_TOKENS / (run_days * 86400)
        out["need_tok_s"], out["need_read_MB_s"], out["need_nodes"] = \
            need, need * BYTES_PER_TOKEN / 1e6, math.ceil(need / node_tok_s)
    if price is not None:
        out["price_per_M"] = out["node_h_per_M"] * price
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--team1-b", type=float, default=sum(TEAM1_SUPPLY_B.values()),
                    help="Team 1 unique tokens, billions (default: #959 draft total)")
    ap.add_argument("--indic-b", type=float, default=None, help="Team 2 Indic unique tokens, billions (pending)")
    ap.add_argument("--core-tok-s", type=float, default=105_000,
                    help="tokenize+write tokens/s per core (default: Team 1 #935, pod worker rate)")
    ap.add_argument("--node-tok-s", type=float, default=8 * 4113,
                    help="training tokens/s per node (default: dry run 2 wall rate 4,113 per GPU x 8, test model)")
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--run-days", type=float, default=None, help="target days for 20T: gives the rate needed")
    ap.add_argument("--restarts-per-day", type=float, default=0.0)
    ap.add_argument("--price", type=float, default=None, help="price per node-hour, with its source")
    a = ap.parse_args()
    total_b = a.team1_b + (a.indic_b or 0.0)
    r = capacity(total_b * 1e9, a.core_tok_s, a.node_tok_s, a.nodes, a.run_days, a.restarts_per_day, price=a.price)
    print(f"unique tokens        {total_b:,.1f} B" + ("" if a.indic_b is not None else "  (Indic pending, Team 2)"))
    print(f"shards (2^26 tokens) {r['shards']:,}  (at least; {r['shard_MiB']:.0f} MiB each)")
    print(f"stored, uint32       {r['stored_TB']:.1f} TB")
    print(f"tokenize once        {r['tokenize_core_h']:,.0f} core-hours at {a.core_tok_s:,.0f} tokens/s per core")
    print(f"read per node        {r['read_MB_s_per_node']:.2f} MB/s; one shard lasts {r['s_per_shard_per_node']:,.0f} s")
    print(f"node-hours per 1M    {r['node_h_per_M']:.5f}  (20T: {r['stage1_node_h']:,.0f} node-h, "
          f"{r['stage1_days']:,.1f} days on {a.nodes} node(s))")
    if "need_tok_s" in r:
        print(f"20T in {a.run_days:g} days needs {r['need_tok_s']:,.0f} tokens/s, {r['need_read_MB_s']:.1f} MB/s read, "
              f"{r['need_nodes']:,} nodes at this rate")
    print(f"cost per 1M tokens   {r['price_per_M']:.4f} at {a.price:g} per node-hour" if "price_per_M" in r else
          "cost per 1M tokens   node-hours per 1M x your price per node-hour (no price in the repo)")


if __name__ == "__main__":
    main()
