# Go Go Gazette

대한민국 관보 `국적·귀화` 테마의 페이지 목록을 수집하는 도구입니다.

## 사용 방법

```bash
cd /Users/mac4/Projects/production/go-go-gazette
python gwanbo.py --format json --max-pages 1 > nationality_pages.json
```

## 옵션

- `-o`, `--output`: 출력 파일 경로. 기본값은 `-` (stdout).
- `--format`: `json` 또는 `csv`.
- `--page-size`: 요청당 가져올 항목 수. 기본값 `50`.
- `--max-pages`: 최대 페이지 수. 지정하지 않으면 전체 페이지를 수집합니다.

## 예시

전체 `국적·귀화` 목록을 JSON으로 수집하려면:

```bash
python gwanbo.py -o nationality_pages.json --format json
```

CSV로 저장하려면:

```bash
python gwanbo.py -o nationality_pages.csv --format csv
```
