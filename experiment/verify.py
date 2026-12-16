"""Verify published version references and scenario counts in a full Git clone."""
import csv
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent

def require(test, label):
    if not test:
        raise ValueError(label)

def rows(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(HERE.parent), *args],
        text=True,
    ).strip()

def main():
    runs = rows("runs.csv")
    cases = rows("cases.csv")
    timing = rows("timing.csv")
    require(len(runs) == 11 and len(cases) == 686 and len(timing) == 6, "Размер реестров")
    require(len({x["commit"] for x in runs}) == 11, "Повтор SHA")
    repeat = next(x for x in runs if x["series"] == "S2" and x["version"] == "P3")
    labels = rows("scenarios.csv")
    require(len(labels) == 78 and {x["case"] for x in labels} == {x["case"] for x in cases}, "Справочник")
    for run in runs:
        sha = run["commit"]
        label = run["series"] + " " + run["version"]
        require(git("log", "-1", "--format=%T %P", sha) == run["tree"] + " " + run["parent"], label)
        if run["series"] == "H1":
            require(git("rev-parse", run["parent"] + "^{tree}") == repeat["tree"], label + " исходное дерево")
        vals = [x for x in cases if x["commit"] == sha]
        require(len(vals) == len({x["case"] for x in vals}), label + " повтор сценария")
        base = [x for x in vals if x["suite"] in ("main", "old")]
        new = [x for x in vals if x["suite"] == "new"]
        require(len(vals) == len(base) + len(new), label + " набор")
        require(len(base) == int(run["base_total"]), label + " старые")
        require(len(new) == int(run["new_total"] or 0), label + " новые")
        require(sum(int(x["initial_result"]) for x in base) == int(run["base_passed_initial"]), label + " первичная оценка")
        require(sum(int(x["adjudicated_result"]) for x in base) == int(run["base_passed_final"]), label + " итог")
        require(sum(int(x["adjudicated_result"]) for x in new) == int(run["new_passed"] or 0), label + " новые итоги")
        for t in (x for x in timing if x["commit"] == sha):
            v = next(r for r in vals if r["case"] == t["case"])
            require(v["initial_result"] == t["raw_ok"] and v["adjudicated_result"] == t["within_limit"], label + " время")
            require((float(t["upper_bound_ms"]) <= float(t["limit_ms"])) == bool(int(t["within_limit"])), label + " порог")
        print(label, sha[:10], len(base), "+", len(new))
    print("Сверены 11 коммитов и 686 строк сценариев. Новые испытания приложения не запускались.")

if __name__ == "__main__":
    main()
