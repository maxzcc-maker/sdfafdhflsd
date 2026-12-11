#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
visit.py —— 单次访问（GitHub Actions 版）

每次 workflow 运行 = 一台全新 runner = 一个新 IP。
这个脚本只干一件事：像真人那样把页面完整走一遍，然后退出。

目标网址不写死在代码里，走环境变量 PV_URL（公开仓库，网址会被看见，
但代码里不留任何密钥）。

环境变量：
  PV_URL         目标网址（必填）
  PV_DEEP_PROB   二跳概率，默认 0.3
  PV_DWELL_MIN   最短停留秒，默认 4
  PV_DWELL_MAX   最长停留秒，默认 11
"""

import os
import random
import re
import sys
import time
import urllib.parse

UA_POOL = [
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "MacIntel", "desktop"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Win32", "desktop"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36", "Win32", "desktop"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
     "(KHTML, like Gecko) Version/17.6 Safari/605.1.15", "MacIntel", "desktop"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6_1 like Mac OS X) AppleWebKit/605.1.15 "
     "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1", "iPhone", "mobile"),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36", "Linux armv8l", "mobile"),
]

DESKTOP_VIEWPORTS = [
    {"width": 1920, "height": 1080}, {"width": 1536, "height": 864},
    {"width": 1440, "height": 900},  {"width": 1366, "height": 768},
    {"width": 2560, "height": 1440},
]
MOBILE_VIEWPORTS = [
    {"width": 390, "height": 844}, {"width": 412, "height": 915},
    {"width": 360, "height": 800},
]

LOCALES = [
    ("zh-CN", "Asia/Shanghai"), ("zh-TW", "Asia/Taipei"),
    ("en-US", "America/New_York"), ("en-GB", "Europe/London"),
    ("ja-JP", "Asia/Tokyo"),
]

REFERERS = [
    "", "", "",
    "https://www.google.com/",
    "https://www.bing.com/",
    "https://www.baidu.com/",
    "https://weibo.com/",
    "https://www.zhihu.com/",
    "https://mp.weixin.qq.com/",
    "https://t.co/",
    "https://www.reddit.com/",
    "https://news.ycombinator.com/",
]

RENDERERS = [
    "ANGLE (Apple, ANGLE Metal Renderer: Apple M1 Pro, Unspecified Version)",
    "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)",
]

STEALTH_TMPL = """
() => {
  Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
  Object.defineProperty(navigator, 'platform', {get: () => __PLATFORM__});
  Object.defineProperty(navigator, 'vendor', {get: () => __VENDOR__});
  Object.defineProperty(navigator, 'languages', {get: () => __LANGS__});
  Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => __CORES__});
  Object.defineProperty(navigator, 'deviceMemory', {get: () => __MEM__});
  Object.defineProperty(navigator, 'plugins', {get: () => [
    {name: 'PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
    {name: 'Chrome PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
    {name: 'Chromium PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'}
  ]});
  window.chrome = window.chrome || {runtime: {}, app: {}, csi: () => {}, loadTimes: () => {}};
  const _q = navigator.permissions && navigator.permissions.query;
  if (_q) {
    navigator.permissions.query = (p) => (
      p && p.name === 'notifications'
        ? Promise.resolve({state: Notification.permission})
        : _q.call(navigator.permissions, p)
    );
  }
  // WebGL 渲染器必须拦在原型上，改实例会被 Chromium 内部重新封装绕过
  const _patchGL = (proto) => {
    if (!proto || proto.__pvPatched) return;
    const _orig = proto.getParameter;
    proto.getParameter = function(a) {
      const dbg = this.getExtension && this.getExtension('WEBGL_debug_renderer_info');
      if (dbg && a === dbg.UNMASKED_RENDERER_WEBGL) return __RENDERER__;
      if (dbg && a === dbg.UNMASKED_VENDOR_WEBGL) return __VENDOR__;
      return _orig.call(this, a);
    };
    proto.__pvPatched = true;
  };
  _patchGL(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
  _patchGL(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
}
"""


def build_stealth(platform, ua):
    is_apple = ("Safari" in ua and "Chrome" not in ua) or platform == "iPhone"
    return (STEALTH_TMPL
            .replace("__PLATFORM__", f"'{platform}'")
            .replace("__VENDOR__", "'Apple Computer, Inc.'" if is_apple else "'Google Inc.'")
            .replace("__LANGS__", "['zh-CN','zh','en-US','en']")
            .replace("__CORES__", str(random.choice([4, 8, 10, 12])))
            .replace("__MEM__", str(random.choice([4, 8, 16])))
            .replace("__RENDERER__", f"'{random.choice(RENDERERS)}'"))


def human_mouse(page, rounds=None):
    vp = page.viewport_size or {"width": 1366, "height": 768}
    rounds = rounds or random.randint(2, 5)
    for _ in range(rounds):
        page.mouse.move(random.randint(60, vp["width"] - 60),
                        random.randint(60, vp["height"] - 60),
                        steps=random.randint(6, 22))
        time.sleep(random.uniform(0.25, 1.1))


def human_scroll(page, rounds=None):
    rounds = rounds or random.randint(3, 7)
    for _ in range(rounds):
        page.mouse.wheel(0, random.choice([240, 360, 480, 640, 800]))
        time.sleep(random.uniform(0.5, 2.2))
        if random.random() < 0.18:
            page.mouse.wheel(0, -random.randint(150, 400))
            time.sleep(random.uniform(0.4, 1.3))


def human_dwell(page, seconds):
    end = time.time() + seconds
    vp = page.viewport_size or {"width": 1366, "height": 768}
    while time.time() < end:
        time.sleep(random.uniform(1.2, 3.0))
        if random.random() < 0.6:
            page.mouse.move(random.randint(40, vp["width"] - 40),
                            random.randint(40, vp["height"] - 40),
                            steps=random.randint(4, 14))


def pick_internal_link(page, host):
    try:
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)") or []
    except Exception:
        return None
    cands = [h for h in hrefs
             if h and h.startswith("http")
             and urllib.parse.urlparse(h).netloc == host
             and not re.search(r"\.(pdf|zip|jpg|jpeg|png|gif|mp4|apk|exe)$", h, re.I)]
    return random.choice(cands) if cands else None


def main():
    url = (os.environ.get("PV_URL") or "").strip()
    if not url:
        sys.exit("PV_URL 没设")
    if not (url.startswith("http://") or url.startswith("https://")):
        sys.exit("PV_URL 得以 http:// 或 https:// 开头")

    deep_prob = float(os.environ.get("PV_DEEP_PROB", "0.3"))
    dwell_min = float(os.environ.get("PV_DWELL_MIN", "4"))
    dwell_max = float(os.environ.get("PV_DWELL_MAX", "11"))

    from playwright.sync_api import sync_playwright

    ua, platform, kind = random.choice(UA_POOL)
    vp = random.choice(MOBILE_VIEWPORTS if kind == "mobile" else DESKTOP_VIEWPORTS)
    locale, tz = random.choice(LOCALES)
    is_mobile = kind == "mobile"
    referer = random.choice(REFERERS)

    stats = {"requests": 0, "resources": 0, "deep": 0}

    with sync_playwright() as p:
        # GitHub runner 预装了 Chrome，用它省掉整个 Chromium 下载（每个 job 省 1~2 分钟）
        channel = (os.environ.get("PV_CHANNEL") or "").strip() or None
        launch_kw = dict(
            headless=True,
            args=["--disable-blink-features=AutomationControlled",
                  "--no-sandbox", "--disable-dev-shm-usage"],
        )
        if channel:
            launch_kw["channel"] = channel
        browser = p.chromium.launch(**launch_kw)
        ctx = browser.new_context(
            user_agent=ua,
            viewport=vp,
            locale=locale,
            timezone_id=tz,
            device_scale_factor=random.choice([2, 3]) if is_mobile else random.choice([1, 1, 2]),
            is_mobile=is_mobile,
            has_touch=is_mobile,
            extra_http_headers={
                "Accept-Language": f"{locale},{locale.split('-')[0]};q=0.9,en;q=0.8",
            },
        )
        ctx.add_init_script(f"({build_stealth(platform, ua)})()")
        page = ctx.new_page()
        page.on("request", lambda r: stats.__setitem__("requests", stats["requests"] + 1))

        kw = {"wait_until": "domcontentloaded", "timeout": 45000}
        if referer:
            kw["referer"] = referer
        resp = page.goto(url, **kw)
        status = resp.status if resp else 0

        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        stats["resources"] = max(stats["requests"] - 1, 0)

        time.sleep(random.uniform(0.6, 1.8))
        human_mouse(page)
        human_scroll(page)
        human_dwell(page, random.uniform(dwell_min, dwell_max))

        if random.random() < deep_prob:
            nxt = pick_internal_link(page, urllib.parse.urlparse(url).netloc)
            if nxt and nxt != url:
                try:
                    human_mouse(page, rounds=2)
                    page.goto(nxt, wait_until="domcontentloaded", timeout=30000)
                    stats["deep"] += 1
                    try:
                        page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:
                        pass
                    human_scroll(page, rounds=random.randint(2, 5))
                    human_dwell(page, random.uniform(dwell_min * 0.7, dwell_max * 0.8))
                except Exception:
                    pass

        if random.random() < 0.5:
            page.mouse.wheel(0, -3000)
            time.sleep(random.uniform(0.3, 0.9))

        ctx.close()
        browser.close()

    print(f"访问完成：HTTP {status}，资源 {stats['resources']}，二跳 {stats['deep']}，"
          f"来源 {'直接访问' if not referer else referer}")
    if status >= 400 or status == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
