"""Verbose pywebview smoke test."""
import sys, os, traceback, struct, platform
# Same WMI-hang workaround the launcher applies.
if os.name == "nt" and getattr(platform, "_uname_cache", None) is None:
    arch = "AMD64" if struct.calcsize("P") * 8 == 64 else "x86"
    platform._uname_cache = platform.uname_result(
        system="Windows", node=os.environ.get("COMPUTERNAME", ""),
        release="10", version="10.0", machine=arch,
    )
    print("(primed platform cache to skip WMI)")
print(f"python: {sys.executable}")
try:
    from importlib.metadata import version
    print(f"pywebview: {version('pywebview')}")
    print(f"pythonnet: {version('pythonnet')}")
    print(f"clr-loader: {version('clr_loader')}")
except Exception as e:
    print(f"version probe: {e}")

print("importing webview...")
import webview
print(f"webview.__file__ = {webview.__file__}")
print(f"webview.platform: {getattr(webview, 'platform', '?')}")

print("creating window...")
w = webview.create_window(
    "test", html="<h1 style='font:48px sans-serif;text-align:center;margin-top:80px'>Hello</h1>",
    width=400, height=300,
)
print(f"window: {w!r}")

print("calling webview.start(debug=True)...")
try:
    webview.start(debug=True)
    print("start() returned cleanly (window closed)")
except Exception:
    print("start() raised:")
    traceback.print_exc()
