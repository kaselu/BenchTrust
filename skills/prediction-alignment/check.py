import json,subprocess,sys
from pathlib import Path
here=Path(__file__).resolve().parent
for name,expected in json.loads((here/"examples/expected.json").read_bytes()).items():
    proc=subprocess.run([sys.executable,"-B","-X","utf8","scripts/align.py","examples/test.csv",
                         "examples/"+name+".csv"],capture_output=True,cwd=here)
    try:
        r=json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        message=proc.stderr.decode("utf-8","replace").strip()
        raise RuntimeError(f"{name}: alignment did not return JSON: {message}") from exc
    assert [proc.returncode,r["status"],r["paired"],r["verified"],r["counts"]]==expected,(name,r)
    print("PASS",name)

from tempfile import TemporaryDirectory
with TemporaryDirectory() as directory:
    root=Path(directory)
    (root/"test.csv").write_text("id,label\n01,A\n",encoding="utf8")
    (root/"pred.csv").write_text("id,y_true,y_pred\n01,1,1\n",encoding="utf8")
    for i,(mapping,code) in enumerate([
        ('{"A":"0"," A ":"1"}',2), ('{"A":"0","A":"1"}',2),
        ('{"é":"0","e\\u0301":"1"}',2), ('{"A":true}',2), ('{"A":1}',0)
    ]):
        out=root/f"report-{i}.json"
        (root/"map.json").write_text(mapping,encoding="utf8")
        result=subprocess.run([sys.executable,"-B","-X","utf8",here/"scripts/align.py",
            "test.csv","pred.csv","--mapping","map.json","--output",out],cwd=root,capture_output=True)
        assert result.returncode==code and out.exists()==(code==0)
        if code==0:
            assert json.loads(out.read_bytes())["verified"]==1
        print("PASS mapping",i+1)
