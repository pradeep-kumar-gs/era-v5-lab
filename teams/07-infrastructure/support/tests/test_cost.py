"""Cost checks. Run: python -m pytest -q support/tests/test_cost.py"""
import math
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..")]
from cost import cost_model, find_unmanaged  # noqa: E402


def test_unmanaged_and_untagged():
    inst = json.load(open(os.path.join(HERE, "fixtures", "cost", "instances.json")))
    nodes = find_unmanaged.slurm_nodes(os.path.join(HERE, "fixtures", "cost", "sinfo.txt"))
    r = find_unmanaged.check(inst, nodes, {"gpu-node-8": 8, "gpu-node-8-prev": 8})
    assert {x["id"] for x in r["unmanaged"]} == {"i-0ccc", "i-0ddd"}   # forgotten box; running but "powered down"
    assert [x["id"] for x in r["untagged"]] == ["i-0ccc"]
    assert r["node_h_per_day_at_risk"] == 48 and r["gpu_h_per_day_at_risk"] == 384   # two 8-GPU nodes, 24 h


def test_young_and_waste():
    assert round(cost_model.young(60, 775 * 60) / 60) == 39          # Session 15 worked example: 39 min
    w = cost_model.waste_share(1800, 1, 300, 600 * 3600)
    assert 0 < w < 0.01


def test_data_capacity_shards_storage_and_cost():
    from cost.data_capacity import capacity
    r = capacity(2 ** 26 * 10 + 1, core_tok_s=1e5, node_tok_s=1e6, nodes=2, run_days=1, price=10)
    assert r["shards"] == 11                                    # a partial shard still counts
    assert r["stored_TB"] == (2 ** 26 * 10 + 1) * 4 / 1e12      # uint32
    assert r["shard_MiB"] == 256
    assert abs(r["node_h_per_M"] - 1e6 / 1e6 / 3600) < 1e-12    # 2 nodes: half the hours each, same node-hours
    assert abs(r["price_per_M"] - 10 * r["node_h_per_M"]) < 1e-12
    assert r["need_nodes"] == math.ceil(20e12 / 86400 / 1e6)
    slow = capacity(1e12, 1e5, 1e6, restarts_per_day=24 / 0.117)  # one node-hour lost per run hour doubles it
    assert abs(slow["node_h_per_M"] - 2 * 1e6 / 1e6 / 3600) < 1e-12
    assert abs(r["prep_core_h_per_M"] - 1e6 / 1e5 / 3600) < 1e-12   # data prep: core-hours per 1M tokens
    assert r["burst_GiB_per_node"] == 2 and r["local_GiB_per_node"] == 4  # 8 ranks x 256 MiB, current + next
