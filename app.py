import os
import io
import csv
import json
import re
from flask import Flask, render_template, request, send_file, session
import google.generativeai as genai

# --- 설정 ---
API_KEY = os.environ.get("GEMINI_API_KEY", "AIzaSyAN7y_3DeNh0sPco24B8ZVB5HEnrY5f6kI")
EXCEL_COLUMNS = ["사용일자", "사용업체명", "사용금액", "증빙구분", "사용내역"]

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "receipt-app-secret-2024")
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 최대 16MB

genai.configure(api_key=API_KEY)


def analyze_receipt(filepath):
    """Gemini API로 영수증 분석"""
    gemini_file = genai.upload_file(path=filepath)

    prompt = f"""이 영수증/카드전표 이미지를 분석해서 아래 JSON 형식으로만 결과를 반환해줘.
다른 설명 없이 순수 JSON 배열만 출력해.

### 필수 규칙 ###
1. '증빙구분' 값은 무조건 "전산자료"
2. 금액은 숫자만 (쉼표 포함 가능, 원 단위)
3. 날짜는 YYYY-MM-DD 형식
4. 값을 모르면 빈 문자열 ""
5. 여러 항목이면 배열에 여러 객체

### 출력 형식 ###
[
  {{
    "사용일자": "2024-03-15",
    "사용업체명": "스타벅스 강남점",
    "사용금액": "5,500",
    "증빙구분": "전산자료",
    "사용내역": "아메리카노"
  }}
]
"""

    # 최신 Gemini 모델 사용
    model = genai.GenerativeModel(model_name="gemini-2.0-flash")
    response = model.generate_content([prompt, gemini_file])

    # JSON 파싱
    text = response.text.strip()
    # 코드블록 제거
    text = re.sub(r'^```json\s*', '', text)
    text = re.sub(r'^```\s*', '', text)
    text = re.sub(r'\s*```$', '', text)

    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]

    rows = []
    for item in data:
        row = [item.get(col, "") for col in EXCEL_COLUMNS]
        rows.append(row)

    return rows


@app.route('/', methods=['GET', 'POST'])
def index():
    error = None
    rows = None
    columns = EXCEL_COLUMNS

    if request.method == 'POST':
        files = request.files.getlist('files')

        if not files or all(f.filename == '' for f in files):
            error = "파일이 선택되지 않았습니다."
        else:
            all_rows = []
            for uploaded_file in files:
                if uploaded_file.filename == '':
                    continue
                try:
                    # 임시 저장
                    upload_dir = '/tmp/receipt_uploads'
                    os.makedirs(upload_dir, exist_ok=True)
                    filepath = os.path.join(upload_dir, uploaded_file.filename)
                    uploaded_file.save(filepath)

                    # Gemini 분석
                    result_rows = analyze_receipt(filepath)
                    all_rows.extend(result_rows)

                    # 임시 파일 삭제
                    os.remove(filepath)

                except json.JSONDecodeError:
                    error = f"'{uploaded_file.filename}' 분석 결과를 파싱할 수 없습니다. 다른 사진으로 시도해보세요."
                except Exception as e:
                    error = f"'{uploaded_file.filename}' 처리 중 오류: {str(e)}"

            if all_rows:
                rows = all_rows
                # 세션에 저장 (다운로드용)
                session['last_rows'] = all_rows
                session['last_columns'] = columns

    return render_template('index.html', error=error, rows=rows, columns=columns)


@app.route('/download')
def download():
    """CSV 다운로드 (엑셀에서 바로 열기 가능)"""
    rows = session.get('last_rows')
    columns = session.get('last_columns', EXCEL_COLUMNS)

    if not rows:
        return "다운로드할 데이터가 없습니다.", 404

    output = io.StringIO()
    output.write('\ufeff')  # UTF-8 BOM (엑셀 한글 깨짐 방지)
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(columns)
    writer.writerows(rows)

    mem = io.BytesIO()
    mem.write(output.getvalue().encode('utf-8'))
    mem.seek(0)

    return send_file(
        mem,
        mimetype='text/csv',
        as_attachment=True,
        download_name='영수증_정리.csv'
    )


if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port, debug=True)