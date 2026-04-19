"""
Entry point: scrape → analyze → report.
Usage: python main.py
"""
import sys
from scraper import scrape_all
from analyzer import batch_analyze
from reporter import generate_report


def main():
    print("=" * 50)
    print("  環境政策輿情日報系統")
    print("=" * 50)

    print("\n[1/3] 爬取新聞中...")
    articles = scrape_all()

    if not articles:
        print("[!] 未取得任何新聞，請確認網路連線或調整關鍵字。")
        sys.exit(1)

    print(f"\n[2/3] 分析 {len(articles)} 則新聞情緒...")
    analyzed = batch_analyze(articles)

    pos = sum(1 for _, s in analyzed if s.label == "正向")
    neu = sum(1 for _, s in analyzed if s.label == "中立")
    neg = sum(1 for _, s in analyzed if s.label == "負向")
    print(f"      正向: {pos}  中立: {neu}  負向: {neg}")

    print("\n[3/3] 產生 daily_report.md...")
    generate_report(analyzed)

    print("\n完成！請開啟 daily_report.md 查看結果。")


if __name__ == "__main__":
    main()
