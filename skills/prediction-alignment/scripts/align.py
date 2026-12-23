"""Astra prediction alignment 1.0.2. Python 3.11+."""
import argparse
import csv
import json
import sys
from pathlib import Path

# The embedded Windows runtime is started with a ._pth file that does not add
# this script directory to sys.path. Keep the skill portable in both runtimes.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pairing import pair, norm


def read_mapping(path):
    """Reject ambiguous aliases before the JSON parser can silently discard them."""
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Mapping exceeds 1 MiB")
    def checked(items):
        data = {}
        for key, value in items:
            alias = norm(key)
            if not alias or alias in data:
                raise ValueError("Mapping keys must be nonempty and unique after trimming and Unicode normalization")
            if type(value) not in (str, int) or not norm(value):
                raise ValueError("Use nonempty string or integer category codes")
            data[alias] = norm(value)
        return data
    result = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=checked)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON mapping object")
    return result


def read(path):
    if path.stat().st_size>12582912: raise ValueError("CSV exceeds 12 MiB")
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.reader(f,strict=True)
        cols=[x.strip() for x in next(reader,[])]
        if not cols or len(cols)>200 or len(cols)!=len(set(cols)) or "" in cols:
            raise ValueError("Invalid columns")
        rows=[]
        while True:
            line=reader.line_num+1
            row=next(reader,None)
            if row is None: break
            if not row: continue
            if len(row)!=len(cols) or len(rows)>=100000: raise ValueError("Invalid row or limit exceeded")
            rows.append((line,dict(zip(cols,row))))
    return cols,rows,"CSV 物理起始行（含表头）"


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("test",type=Path)
    parser.add_argument("pred",type=Path)
    for key,default in dict(id="",pred_id="",label="label",truth="y_true",prediction="y_pred",fold="").items():
        parser.add_argument("--"+key.replace("_","-"),default=default)
    parser.add_argument("--mapping",type=Path)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--show-labels",action="store_true")
    args=parser.parse_args()
    try:
        mapping=read_mapping(args.mapping) if args.mapping else {}
        test,pred=read(args.test),read(args.pred)
        result=pair(test,pred,args.id,args.label,args.truth,args.prediction,mapping,args.fold,pred_id=args.pred_id)
        if args.prediction not in pred[0] or args.prediction==args.truth or any(not r[args.prediction].strip() for _,r in pred[1]):
            previous=result["summary"]
            result.update(status="suspected" if result["status"]=="suspected" else "note",
                          summary="缺少独立且完整的预测列，仅检查 ID 和真值。"+previous)
        missing=[]
        for columns,key,side in [(test[0],args.id or result.get("sample_id"),"测试 ID"),
                                 (pred[0],args.pred_id or result.get("prediction_id"),"预测 ID"),
                                 (test[0],args.label,"测试标签"),(pred[0],args.truth,"真值"),
                                 (pred[0],args.prediction,"预测")]:
            if key not in columns:
                missing.append(side)
        if missing:
            result["headers"]={"test":test[0],"predictions":pred[0]}
            result["missing_roles"]=missing
            result["mapping_help"]="确认表头含义后加 --id 测试ID列 --pred-id 预测ID列 --label 标签列 --truth 真值列 --prediction 预测列"
            result["summary"]+=" 请核对："+ "、".join(missing)+"。"
        if not args.show_labels: result.pop("label_examples",None)
        content=json.dumps(result,ensure_ascii=False,indent=2)
        if args.output:
            with args.output.open("x",encoding="utf-8") as f: f.write(content+"\n")
        print(content)
        return 0 if result["status"]=="clear" else 1
    except (OSError,ValueError,csv.Error) as exc: parser.error(str(exc))

if __name__=="__main__": raise SystemExit(main())
