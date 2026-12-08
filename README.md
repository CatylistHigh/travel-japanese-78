# 6개월 여행 일본어 — 78회 독학 교재 사이트

한국어 화자가 주 3회, 1회 60분씩 26주(78회) 동안 공부해 일본 여행에서 띄엄띄엄 대화하고 표지판·간판·상품을 읽을 수 있도록 만든 무료 교재 사이트입니다. 교재 속 모든 일본어에 재생 버튼이 있어 발음을 들을 수 있습니다.

## 구조

- `content/book.md` — 교재 원고(마크다운)
- `content/kanji_readings.tsv` — 한자 낱자를 읽을 때 쓰는 읽기 지정표
- `content/about.md` — 사이트 소개·라이선스
- `assets/` — CSS, JS, 파비콘
- `build.py` — 원고를 `dist/`의 정적 HTML로 바꾸고, 일본어 구간마다 Open JTalk로 mp3 음원을 만든다
- `dist/` — 배포되는 결과물(Netlify가 이 폴더를 그대로 공개한다)

## 다시 빌드하기

```bash
pip install markdown beautifulsoup4 pyopenjtalk numpy
python3 build.py            # 페이지 + 새로 필요한 음원만 생성
python3 build.py --no-audio # 페이지만
```

ffmpeg(libmp3lame)가 필요합니다. 이미 있는 음원은 다시 만들지 않으며, 쓰이지 않는 음원은 지웁니다.

## 라이선스

- 음성 모델: HTS Voice "Mei" © 2009–2013 Nagoya Institute of Technology, CC BY 3.0. 합성 음성 파일도 같은 조건으로 배포합니다.
- 음성합성: Open JTalk (Modified BSD), pyopenjtalk (MIT)
