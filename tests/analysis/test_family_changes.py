from contextlib import closing

from modules.analysis.changes import change_rows
from modules.analysis.families import FAMILIES, build_families
from shared.db import connect, init_database
from shared.graph_read import get_snapshot


def test_diamond_cycle_shared_descendant_and_unknown_month(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "analysis.db"))
    init_database()
    with closing(connect()) as conn:
        conn.execute("INSERT INTO snapshots(id,source,snapshot_date,rule_version) VALUES('s','test','2025-03-01','r')")
        q, llama = FAMILIES["Qwen2.5"][0], FAMILIES["Llama 3.1"][0]
        conn.executemany("INSERT INTO models(snapshot_id,model_id,created) VALUES('s',?,?)",
                         [(q,None),(llama,None),("A","2025-01-01"),("B",None),("C","2025-03-01")])
        relations = [(q,"A","finetune"),(q,"B","unknown"),("A","C","merge"),("B","C","merge"),
                     ("C",q,"finetune"),(llama,"C","quantized")]
        for i,(p,c,k) in enumerate(relations):
            conn.execute("""INSERT INTO relations(id,snapshot_id,parent_id,child_id,relation_type)
                            VALUES(?,'s',?,?,?)""", (str(i),p,c,k))
        report = build_families(conn, get_snapshot(conn,"s"),"declared")
        assert report["months"] == ["2025-01","2025-02","2025-03"]
        a,b,_ = report["families"]
        assert a["descendants"] == 3 and a["missing_dates"] == 1
        assert a["cumulative"] == [1,1,2]
        assert a["types"] == dict(finetune=1, adapter=0, quantized=0, merge=2, unknown=1)
        assert b["descendants"] == 4  # shared C, then the cycle reaches Qwen and its two children
        assert len(report["observations"]) == 2


def test_second_type_on_same_pair_has_zero_unfiltered_degree_delta(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "diff.db"))
    init_database()
    with closing(connect()) as conn:
        conn.execute("INSERT INTO snapshots(id,source,snapshot_date,rule_version) VALUES('s','test','2025-03-01','r')")
        conn.execute("INSERT INTO relations(id,snapshot_id,parent_id,child_id) VALUES('old','s','p','c')")
        conn.execute("""INSERT INTO relations(id,snapshot_id,parent_id,child_id,relation_type,is_baseline,origin,status)
                        VALUES('new','s','p','c','finetune',0,'candidate','confirmed')""")
        conn.execute("INSERT INTO verification_runs(id,snapshot_id,model_id,result) VALUES(1,'s','c','{}')")
        conn.execute("""INSERT INTO verification_decisions VALUES('new',1,1,'["ev_supported"]')""")
        assert change_rows(conn,"s")[0]["delta"] == 0
        typed, = change_rows(conn,"s","finetune")
        assert typed["delta"] == 1 and typed["evidence_ids"] == ["ev_supported"]
