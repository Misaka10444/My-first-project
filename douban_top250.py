import csv
import os
import re
import time
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
CSV_HEADER = ["排名", "电影名", "评分", "评价人数", "导演", "年份", "国家/地区", "链接"]
EXPECTED_RANKS = set(range(1, 251))


def parse_movie(movie):
    rank = int(movie.select_one(".pic em").get_text(strip=True))
    title_elem = movie.select_one(".title")
    title = title_elem.get_text(strip=True) if title_elem else "未知"
    rating_elem = movie.select_one(".rating_num")
    rating = rating_elem.get_text(strip=True) if rating_elem else "未知"

    review_count = "未知"
    for span in movie.select("span"):
        match = re.fullmatch(r"(\d+(?:[,，]\d{3})*)\s*人评价", span.get_text(strip=True))
        if match:
            review_count = match.group(1).replace(",", "").replace("，", "")
            break

    director = year = country = "未知"
    info = movie.select_one(".bd p:first-child")
    if info:
        for br in info.select("br"):
            br.replace_with("\n")
        info_text = info.get_text()
        director_match = re.search(r"导演:\s*([^\d主\n]+)", info_text)
        if director_match:
            director = director_match.group(1).strip()
        for line in info_text.splitlines():
            fields = line.strip().split("/", 2)
            if len(fields) < 2:
                continue
            year_match = re.fullmatch(r"(\d{4})(?:\s*[（(][^）)]*[）)])?", fields[0].strip())
            if year_match:
                year = year_match.group(1)
                country = fields[1].strip() or "未知"
                break

    link_elem = movie.select_one("a[href]")
    link = link_elem["href"] if link_elem else ""
    return [rank, title, rating, review_count, director, year, country, link]


def save_csv(output_path, rows):
    temporary_path = None
    try:
        # 在目标目录写入临时文件，并先关闭文件，再替换正式文件。
        with NamedTemporaryFile(
            mode="w", dir=output_path.parent, newline="", encoding="utf-8-sig", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            writer = csv.writer(temporary_file)
            writer.writerow(CSV_HEADER)
            writer.writerows(rows)
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main(output_path=Path("douban_top250_full.csv")):
    all_data = []
    with requests.Session() as session:
        adapter = HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1))
        session.mount("https://", adapter)

        for page in range(10):
            if page:
                time.sleep(2)
            url = f"https://movie.douban.com/top250?start={page * 25}"
            try:
                response = session.get(url, headers=HEADERS, timeout=10)
                response.raise_for_status()
            except requests.exceptions.RequestException as error:
                print(f"第 {page + 1} 页请求失败：{error}")
                continue

            soup = BeautifulSoup(response.text, "html.parser")
            movies = soup.select(".item")
            if not movies:
                print(f"第 {page + 1} 页未获取到电影条目。")
                break

            print(f"正在抓取第 {page + 1} 页……")
            for movie in movies:
                try:
                    row = parse_movie(movie)
                except (AttributeError, ValueError) as error:
                    print(f"  解析某部电影时出错：{error}")
                    continue
                all_data.append(row)
                print(f"  已抓取：{row[0]} {row[1]} {row[2]} 分")

    rank_counts = Counter(row[0] for row in all_data)
    missing = EXPECTED_RANKS - rank_counts.keys()
    unexpected = rank_counts.keys() - EXPECTED_RANKS
    duplicates = [rank for rank, count in rank_counts.items() if count > 1]
    if missing or unexpected or duplicates:
        print(f"抓取结果不完整，共取得 {len(all_data)} 条记录，未替换 {output_path}。")
        if missing and all_data:
            print(f"缺失排名：{sorted(missing)}")
        if unexpected:
            print(f"范围外排名：{sorted(unexpected)}")
        if duplicates:
            print(f"重复排名：{sorted(duplicates)}")
        return 1

    all_data.sort(key=lambda row: row[0])
    save_csv(output_path, all_data)
    print(f"全部 {len(all_data)} 部电影抓取完成，已保存到 {output_path}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
