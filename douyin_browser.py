"""抖音搜索与评论区导航助手。

本脚本负责打开页面、搜索、筛选、进入视频和打开评论区。
点赞及评论发送需由用户在浏览器中逐条人工完成，避免批量互动或误发。
"""

from __future__ import annotations

import os
import random
import re
import time
from pathlib import Path

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


DOUYIN_URL = "https://www.douyin.com"
USER_DATA_DIR = Path(r".\douyin_user_data")
SEARCH_KEYWORD = os.getenv("SEARCH_KEYWORD", "").strip()


def human_pause(low: float = 2.5, high: float = 4.5) -> None:
    """在页面导航之间留出自然的观察时间。"""
    time.sleep(random.uniform(low, high))


def wait_for_page_ready(
    page: Page, next_step: str, low: float = 4.0, high: float = 7.0
) -> None:
    """等待基础页面状态和异步渲染完成，再执行下一关键步骤。"""
    print(f"[等待加载] {next_step}……")
    try:
        page.wait_for_load_state("domcontentloaded", timeout=10_000)
    except PlaywrightTimeoutError:
        print("[提示] 页面仍有资源加载，继续等待动态内容渲染。")
    delay = random.uniform(low, high)
    page.wait_for_timeout(int(delay * 1_000))


def first_visible(locator: Locator) -> Locator | None:
    """返回 locator 中第一个可见元素。"""
    try:
        for index in range(min(locator.count(), 12)):
            candidate = locator.nth(index)
            if candidate.is_visible():
                return candidate
    except Exception as exc:
        print(f"[提示] 查找可见元素失败：{exc}")
    return None


def login_dialog_visible(page: Page) -> bool:
    """判断扫码、验证码或密码登录界面是否正在显示。"""
    candidates = [
        page.get_by_role("dialog").filter(
            has_text=re.compile(r"扫码登录|验证码登录|密码登录|登录后"
        )),
        page.get_by_text(
            re.compile(r"扫码登录|验证码登录|密码登录"), exact=False
        ),
    ]
    return any(first_visible(locator) is not None for locator in candidates)


def wait_for_login(page: Page, timeout_seconds: int = 120) -> None:
    """出现登录界面时，等待用户登录成功；最长等待两分钟。"""
    if not login_dialog_visible(page):
        return

    print("[等待] 检测到登录界面，请在 Edge 中完成登录（最长等待 2 分钟）。")
    deadline = time.monotonic() + timeout_seconds
    next_notice = time.monotonic() + 15

    while time.monotonic() < deadline:
        page.wait_for_timeout(1_000)
        if not login_dialog_visible(page):
            human_pause(1.0, 2.0)
            print("[完成] 已检测到登录界面关闭，继续执行后续步骤。")
            return
        if time.monotonic() >= next_notice:
            remaining = max(0, int(deadline - time.monotonic()))
            print(f"[等待] 登录界面仍然存在，剩余约 {remaining} 秒。")
            next_notice += 15

    raise TimeoutError("等待登录超时（120 秒），脚本已停止，请重新运行后登录。")


def find_search_box(page: Page) -> Locator:
    locator = page.locator(
        'input[placeholder*="搜索"], textarea[placeholder*="搜索"]'
    )
    search_box = first_visible(locator)
    if search_box is None:
        raise RuntimeError("找不到 placeholder 含“搜索”的输入框。")
    return search_box


def search(page: Page, keyword: str) -> None:
    try:
        wait_for_page_ready(page, "准备输入搜索关键词")
        search_box = find_search_box(page)
        search_box.click(timeout=5_000)
        human_pause(1.0, 2.0)
        search_box.fill(keyword)
        human_pause(1.5, 2.5)
        search_box.press("Enter")
        page.wait_for_load_state("domcontentloaded", timeout=15_000)
        wait_for_page_ready(page, "等待搜索结果完全显示", 7.0, 10.0)
        wait_for_login(page)
        print(f"[完成] 已搜索：{keyword}")
    except Exception as exc:
        raise RuntimeError(f"执行搜索失败：{exc}") from exc


def click_text_option(page: Page, texts: tuple[str, ...], timeout: int = 5_000) -> bool:
    """按文本依次尝试可见按钮或普通文本元素。"""
    for text in texts:
        candidates = [
            page.get_by_role("button", name=re.compile(rf"^{re.escape(text)}$")),
            page.get_by_text(text, exact=True),
        ]
        for locator in candidates:
            target = first_visible(locator)
            if target is None:
                continue
            try:
                target.click(timeout=timeout)
                return True
            except Exception as exc:
                print(f"[提示] 点击“{text}”失败，继续尝试：{exc}")
    return False


def filter_half_year(page: Page) -> bool:
    """从右上角“筛选”菜单的“发布时间”分组选择半年内。"""
    try:
        wait_for_page_ready(page, "准备打开筛选面板", 5.0, 8.0)
        # 名称可能包含下拉箭头；同时兼容 button、aria 弹出控件和普通文本节点。
        candidates = [
            page.get_by_text("筛选", exact=True),
            page.get_by_role("button", name=re.compile(r"^\s*筛选")),
            page.locator('[aria-haspopup="menu"], [aria-haspopup="true"]').filter(
                has_text=re.compile(r"筛选")
            ),
        ]

        publish_time = None
        last_error: Exception | None = None
        for attempt in range(1, 4):
            filter_button = None
            for candidate in candidates:
                filter_button = first_visible(candidate)
                if filter_button is not None:
                    break
            if filter_button is None:
                raise RuntimeError("找不到右上角的“筛选”按钮。")

            try:
                filter_button.scroll_into_view_if_needed(timeout=5_000)
                box = filter_button.bounding_box()
                if box is None:
                    raise RuntimeError("无法取得“筛选”按钮的屏幕位置。")

                center_x = box["x"] + box["width"] / 2
                center_y = box["y"] + box["height"] / 2
                page.mouse.move(center_x, center_y)
                page.wait_for_timeout(800)
                page.mouse.dblclick(center_x, center_y, delay=180)
                print(
                    f"[操作] 鼠标已移动到“筛选”并完成双击"
                    f"（第 {attempt} 次，x={center_x:.0f}, y={center_y:.0f}）。"
                )
                human_pause(2.5, 4.0)
                page.get_by_text("发布时间", exact=True).first.wait_for(
                    state="visible", timeout=5_000
                )
                publish_time = first_visible(page.get_by_text("发布时间", exact=True))
                if publish_time is not None:
                    break
            except Exception as exc:
                last_error = exc
                print(f"[提示] 筛选面板尚未出现，准备重试：{exc}")
                human_pause(2.0, 3.0)

        if publish_time is None:
            raise RuntimeError(
                f"点击后未出现“发布时间”筛选面板。最后错误：{last_error}"
            )
        print("[完成] 已确认筛选面板打开。")
        human_pause(2.0, 3.5)

        # 从“发布时间”向上找到同时包含半年选项的面板，避免点到页面其他同名文字。
        panel = publish_time.locator(
            "xpath=ancestor::*[self::div or self::section]"
            "[.//*[normalize-space()='半年内' or normalize-space()='近半年']][1]"
        )
        option = first_visible(panel.get_by_text("半年内", exact=True))
        if option is None:
            option = first_visible(panel.get_by_text("近半年", exact=True))
        if option is None:
            # 页面结构变化时，仍以精确文本作后备定位。
            option = first_visible(page.get_by_text("半年内", exact=True))
        if option is None:
            option = first_visible(page.get_by_text("近半年", exact=True))
        if option is None:
            raise RuntimeError("“发布时间”分组中找不到“半年内/近半年”。")

        option.click(timeout=8_000)
        print("[完成] 已选择发布时间“半年内”。")
        wait_for_page_ready(page, "等待半年内的搜索结果刷新", 7.0, 10.0)
        return True
    except Exception as exc:
        print(f"[警告] 时间筛选未完成：{exc}")
        return False


def switch_to_single_column(page: Page) -> bool:
    """点击筛选按钮左侧的“单列”，直接进入单列视频模式。"""
    try:
        wait_for_page_ready(page, "准备切换到单列模式", 4.0, 7.0)
        candidates = [
            page.get_by_role("button", name=re.compile(r"^\s*单列\s*$")),
            page.get_by_text("单列", exact=True),
        ]
        single_button = None
        for candidate in candidates:
            single_button = first_visible(candidate)
            if single_button is not None:
                break
        if single_button is None:
            raise RuntimeError("找不到“筛选”左侧的“单列”按钮。")

        single_button.scroll_into_view_if_needed(timeout=5_000)
        box = single_button.bounding_box()
        if box is None:
            raise RuntimeError("无法取得“单列”按钮的屏幕位置。")
        center_x = box["x"] + box["width"] / 2
        center_y = box["y"] + box["height"] / 2
        page.mouse.move(center_x, center_y)
        page.wait_for_timeout(800)
        page.mouse.click(center_x, center_y)
        print("[完成] 已点击“单列”，不再点击左上角视频卡片。")
        wait_for_page_ready(page, "等待单列视频页面加载", 7.0, 10.0)
        page.locator("video").first.wait_for(state="attached", timeout=20_000)
        return True
    except Exception as exc:
        print(f"[警告] 切换单列模式失败：{exc}")
        return False


def open_first_video(page: Page) -> Page:
    """按屏幕位置点击结果网格左上角的第一张视频大封面。"""
    wait_for_page_ready(page, "准备定位第一个视频", 4.0, 7.0)
    links = page.locator('a[href*="/video/"]')
    visible_cards: list[tuple[float, float, float, Locator]] = []
    try:
        for index in range(min(links.count(), 100)):
            candidate = links.nth(index)
            if not candidate.is_visible():
                continue
            box = candidate.bounding_box()
            if box is None:
                continue
            # 排除标题、作者名等较小链接，只保留类似截图红框的大封面/卡片。
            if box["width"] < 140 or box["height"] < 100:
                continue
            visible_cards.append(
                (box["y"], box["x"], -(box["width"] * box["height"]), candidate)
            )
    except Exception as exc:
        raise RuntimeError(f"读取视频卡片位置失败：{exc}") from exc

    if not visible_cards:
        raise RuntimeError("搜索结果中找不到可见的视频大封面链接。")

    # y 坐标优先、x 坐标其次：即从上到下、从左到右的第一张卡片。
    visible_cards.sort(key=lambda item: (round(item[0] / 20), item[1], item[2]))
    link = visible_cards[0][3]
    selected_box = link.bounding_box()
    if selected_box is not None:
        print(
            "[定位] 第一张视频卡片："
            f"x={selected_box['x']:.0f}, y={selected_box['y']:.0f}, "
            f"宽={selected_box['width']:.0f}, 高={selected_box['height']:.0f}"
        )

    old_pages = list(page.context.pages)
    link.scroll_into_view_if_needed(timeout=5_000)
    human_pause(2.0, 3.5)
    link.click(timeout=8_000)
    wait_for_page_ready(page, "等待视频播放页打开", 6.0, 9.0)
    new_pages = [item for item in page.context.pages if item not in old_pages]
    video_page = new_pages[-1] if new_pages else page
    video_page.bring_to_front()
    try:
        video_page.wait_for_load_state("domcontentloaded", timeout=15_000)
    except PlaywrightTimeoutError:
        print("[提示] 播放页仍在加载，继续等待页面内容。")
    video_page.locator("video").first.wait_for(state="attached", timeout=20_000)
    print("[完成] 已进入第一个视频。")
    return video_page


def comment_panel_visible(page: Page) -> bool:
    """以语义文本判断评论区状态，不依赖动态 class。"""
    indicators = page.get_by_text(re.compile(r"评论\s*\d*|全部评论|暂无评论"))
    return first_visible(indicators) is not None


def set_comment_panel(page: Page, should_open: bool, is_open: bool) -> bool:
    """仅在目标状态与内部状态不同时按 X，并用页面状态校正。"""
    observed = comment_panel_visible(page)
    if observed != is_open:
        is_open = observed
    if is_open == should_open:
        return is_open

    try:
        page.keyboard.press("x")
        human_pause(1.0, 2.0)
        observed = comment_panel_visible(page)
        if observed == should_open:
            print(f"[完成] 评论区已{'打开' if should_open else '关闭'}。")
            return observed
        print("[警告] 按 X 后未能确认评论区状态；内部状态保持不变。")
    except Exception as exc:
        print(f"[警告] 切换评论区失败：{exc}")
    return is_open


def sort_comments_latest(page: Page) -> None:
    try:
        if not click_text_option(page, ("最热", "默认", "排序"), timeout=3_000):
            print("[提示] 未找到评论排序入口，可在浏览器中手动切换。")
            return
        human_pause(0.8, 1.5)
        if not click_text_option(page, ("最新",), timeout=3_000):
            print("[提示] 排序菜单中未找到“最新”，可在浏览器中手动切换。")
            return
        human_pause(1.5, 3.0)
        print("[完成] 评论已切换为“最新”。")
    except Exception as exc:
        print(f"[警告] 切换评论排序失败：{exc}")


def interactive_video_loop(page: Page) -> None:
    """浏览器内人工互动；终端只负责评论栏和视频导航。"""
    is_comment_open = False
    wait_for_page_ready(page, "等待视频播放器稳定后打开评论区", 5.0, 8.0)
    is_comment_open = set_comment_panel(page, True, is_comment_open)
    if is_comment_open:
        sort_comments_latest(page)

    print("\n请在浏览器中逐条人工点赞或回复。")
    print("终端命令：n=下一视频，x=开/关评论区，q=退出。")
    while True:
        command = input("命令 [n/x/q]：").strip().lower()
        if command == "q":
            return
        if command == "x":
            is_comment_open = set_comment_panel(page, not is_comment_open, is_comment_open)
            if is_comment_open:
                sort_comments_latest(page)
            continue
        if command != "n":
            print("请输入 n、z 或 q。")
            continue

        try:
            is_comment_open = set_comment_panel(page, False, is_comment_open)
            page.keyboard.press("ArrowDown")
            human_pause(3.0, 5.0)
            page.locator("video").first.wait_for(state="attached", timeout=15_000)
            is_comment_open = set_comment_panel(page, True, is_comment_open)
            if is_comment_open:
                sort_comments_latest(page)
        except Exception as exc:
            print(f"[警告] 切换视频失败：{exc}")


def main() -> None:
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA_DIR),
            channel="msedge",
            headless=False,
            no_viewport=True,
            args=["--start-maximized"],
        )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            print("[步骤 1] 正在打开抖音，请稍候……")
            page.goto(DOUYIN_URL, wait_until="domcontentloaded", timeout=30_000)
            human_pause(5.0, 8.0)
            wait_for_login(page)

            print("[完成] 抖音已打开。请先确认页面显示正常。")
            input("准备好后按 Enter，再开始搜索：")

            keyword = SEARCH_KEYWORD or input("请输入搜索关键词：").strip()
            if not keyword:
                raise RuntimeError("搜索关键词不能为空。")

            print("[步骤 2] 开始搜索……")
            search(page, keyword)
            if not filter_half_year(page):
                raise RuntimeError("未成功应用“半年内”筛选，因此不会点击视频。")
            print("[步骤 3] 筛选完成，准备切换到单列模式……")
            if not switch_to_single_column(page):
                raise RuntimeError("未成功切换到单列模式。")
            interactive_video_loop(page)
        except KeyboardInterrupt:
            print("\n[退出] 已收到中断。")
        except Exception as exc:
            print(f"[错误] 自动导航未完成：{exc}")
        finally:
            print("\n[保持打开] Edge 不会自动关闭，你可以继续检查或操作页面。")
            try:
                input("需要结束时，请在终端按 Enter 关闭脚本和浏览器：")
            except (EOFError, KeyboardInterrupt):
                print("\n[退出] 正在结束脚本。")


if __name__ == "__main__":
    main()
