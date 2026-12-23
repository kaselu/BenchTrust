"""Generate fictional inputs on demand. No external resources."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import io, json, sys

TABLES={"test.csv":b"id,label\n001,A\n002,B\n003,A\n004,B\n",
        "predictions.csv":b"id,prediction\n004,B\n003,A\n002,B\n001,B\n"}


def bundle(files):
    stream=io.BytesIO()
    with ZipFile(stream,"w") as z:
        for path, data in files.items():
            z.writestr(ZipInfo(path),data)
    return stream.getvalue()


def sample(body="本次正式签收 R4。",missing=False,head="本期验收以签收凭证 Z82 为准。"):
    docs={"Z11":dict(role="order",scope="acceptance",seq=12,path="order.txt"),
          "Z82":dict(role="receipt",scope="acceptance",seq=11,path="receipt.txt")}
    index=dict(documents=docs,tables=list(TABLES),runs={"R4":[sha256(data).hexdigest() for data in TABLES.values()]})
    files={**TABLES,"demo.btindex.json":json.dumps(index),"order.txt":head}
    if not missing:
        files["receipt.txt"]=body
    return bundle(files)


if __name__=="__main__":
    folder=Path(sys.argv[1] if len(sys.argv)>1 else "demo")
    folder.mkdir(parents=True,exist_ok=False)
    for name,raw in [("tables",bundle({**TABLES,"train.csv":"id\n021\n022\n"})),
                     ("approved",sample()),("missing",sample(missing=True))]:
        (folder/(name+".zip")).write_bytes(raw)
