"""발표 리허설 중 맨 앞 프로그램이 바뀐 시각을 기록한다(macOS).

슬라이드 → 앱 → 슬라이드로 오간 시각과 앱에 머문 시간을 재서, 5장 시연 90초(3:25~4:55)를 지켰는지 확인한다.
화면을 조작하지 않고 `lsappinfo front`만 읽는다. 권한 요청이 뜨지 않는다.

  python3 scripts/rehearse_switch_log.py            # Ctrl+C로 끝내면 요약을 낸다
  python3 scripts/rehearse_switch_log.py --seconds 600 --demo-app "Google Chrome" --budget 90

발표를 시작할 때 실행하면 경과 시간이 발표 시계와 같아진다.
"""
import argparse
import subprocess
import sys
import time


def front_app():
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        info = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return info.partition("=")[2].strip().strip('"') or None


def clock(seconds):
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=0, help="이 시간이 지나면 끝낸다(0이면 Ctrl+C까지)")
    parser.add_argument("--interval", type=float, default=0.05, help="확인 간격(초)")
    parser.add_argument("--demo-app", default="Google Chrome", help="시연 앱을 띄운 브라우저 이름")
    parser.add_argument("--budget", type=float, default=90, help="시연 앱에 머물 수 있는 시간(초)")
    args = parser.parse_args()

    start = time.monotonic()
    current = front_app()
    if current is None:
        sys.exit("맨 앞 프로그램을 읽지 못했어요. macOS에서 실행해 주세요.")
    events = [(0.0, current)]
    print(f"{clock(0)}  시작 · 맨 앞: {current}", flush=True)
    try:
        while not args.seconds or time.monotonic() - start < args.seconds:
            time.sleep(args.interval)
            name = front_app()
            if name and name != current:
                elapsed = time.monotonic() - start
                print(f"{clock(elapsed)}  {current} → {name}", flush=True)
                events.append((elapsed, name))
                current = name
    except KeyboardInterrupt:
        pass
    end = time.monotonic() - start
    events.append((end, None))

    print(f"\n총 {clock(end)} 동안 프로그램 전환 {len(events) - 2}회")
    stays = [(a, t0, t1 - t0) for (t0, a), (t1, _) in zip(events, events[1:])]
    for app, t0, length in stays:
        mark = ""
        if app == args.demo_app:
            mark = "  ← 시연 " + ("예산 안" if length <= args.budget else f"예산 {args.budget:.0f}초 초과 {length - args.budget:.1f}초")
        print(f"  {clock(t0)}부터 {length:6.1f}초  {app}{mark}")
    demo = [length for app, _, length in stays if app == args.demo_app]
    if demo:
        print(f"시연 앱({args.demo_app})에 머문 시간 합계 {sum(demo):.1f}초, 가장 긴 구간 {max(demo):.1f}초")


if __name__ == "__main__":
    main()
