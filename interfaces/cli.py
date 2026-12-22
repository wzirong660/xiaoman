"""终端接口：只负责输入输出，编排在 turn_service。"""
import argparse, json, sys, uuid
from pathlib import Path
D=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(D))
from application.turn_service import reply as turn_reply
from domain.profiles import PROFILES
from infrastructure.bootstrap import configure; configure()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--trace",action="store_true",help="把每轮写进 traces/日期.jsonl，并在终端打印一行")
    ap.add_argument("--model",choices=["deepseek","deepseek-pro","doubao","doubao-pro"],default="deepseek-pro")
    ap.add_argument("--plain",action="store_true",help="不用暖语气")
    ap.add_argument("--subtle",action="store_true",help="加含蓄语气块")
    ap.add_argument("--session",default="default",help="会话 ID")
    ap.add_argument("--profile",choices=list(PROFILES),help="本轮用某个关系档位预览；只影响提示词，不写库")
    args=ap.parse_args()
    if args.profile:
        print(f"[profile] {args.profile}｜风格 {PROFILES[args.profile]['style']}｜只影响本次会话")
    history=[]; last=None
    print("小满 v2 · CLI；/quit 退出，/trace 看上一轮。")
    while True:
        try: his=input("你：").strip()
        except EOFError: break
        if not his: continue
        if his=="/quit": break
        if his=="/trace":
            print(last or "还没有记录。"); continue
        try:
            rec=turn_reply(his,history=history,provider=args.model,plain=args.plain,
                           profile=args.profile,subtle=args.subtle,trace=args.trace,session_id=args.session,
                           request_id=f"cli-{uuid.uuid4().hex[:12]}")
        except Exception as e:
            print("模型失败：",str(e)[:120]); continue
        print("她：",rec["reply"])
        if args.trace:
            st=rec["stage"]
            print(f"  [trace] {rec['model']}｜{st['age']}岁 {st['grade']}｜方式 {rec['mode']}｜事实 {rec['facts'] or '无'}｜提示词 {rec['chars']} 字")
        last=json.dumps(rec,ensure_ascii=False,indent=1)
        history += [{"role":"user","content":his},{"role":"assistant","content":rec["reply"]}]


if __name__=="__main__": main()
