# AI Financial Moat Analysis — Team 4

Ứng dụng duy nhất kế thừa luồng phân tích của [eriktaylor/ai-agent-moat](https://github.com/eriktaylor/ai-agent-moat), sau đó bổ sung bốn module có thể demo riêng: Data, RAG, Persona và Integration.

## 1. Bốn module và cách demo

| Module | Đầu vào | Kết quả cần trình bày |
|---|---|---|
| **1. Data Acquisition & Search** | Ticker bất kỳ | Tài liệu thu thập; số tài liệu theo 4 tầng; tài liệu trùng/gần trùng; Duplicate Rate; thời gian thu thập; trạng thái cache và lỗi từng tầng. |
| **2. Dynamic RAG & Vector Retrieval** | Ticker + câu hỏi nghiên cứu | Top-K đoạn văn; Similarity Score chuẩn hóa theo lượt truy vấn; URL; Citation ID `[n]`; phương pháp BM25 hoặc Hybrid. |
| **3. Multi-Persona & Investment Analysis** | Ticker + Gemini API key | Market Investor, Value Investor, Devil's Advocate; luận điểm FACT/INFERENCE/ASSUMPTION; phản biện theo `target_claim_id`; radar moat 5 chiều; ECR/RCC và citation audit. |
| **4. Quant Engine & Lead Analyst** | Ticker + Gemini API key | Quant Metrics; scorecard 0–100; ba persona; Consensus Rating; báo cáo cuối và file xuất `.md`/`.json`. |

Tab **Four-Module Demo Workspace** cho phép chạy từng module riêng. Khi chạy pipeline đầy đủ, hệ thống thực thi upstream `ResearchAgent` trước và giữ nguyên bốn đầu ra gốc (Market, Value, Devil's Advocate, Final Summary); sau đó mới chạy các phần mở rộng. Hai nhóm kết quả được hiển thị tách biệt để không thay thế hoặc ghi đè báo cáo gốc.

Pipeline upstream dùng nguyên các phương thức và prompt trong `research_agent.py`; nội dung phản hồi được giữ nguyên trong kết quả upstream. Không thể bảo đảm câu chữ giống từng lần chạy vì kết quả phụ thuộc model Gemini, tìm kiếm web, dữ liệu thị trường và thời điểm chạy. Model mặc định hiện tại là `gemini-3.1-flash-lite` để phù hợp cấu hình API đã dùng; có thể chọn model khác trong sidebar.

Để giảm thời gian tạo ba báo cáo upstream, FAISS được dựng một lần và tái sử dụng giữa các persona khi bộ tài liệu không đổi; khi nguồn thay đổi, chỉ mục được dựng lại. Điều này không bỏ lượt gọi Gemini nào và không thay đổi prompt hay nội dung được truy xuất.

## 1.1. Một ứng dụng

- `http://localhost:8502`: ứng dụng duy nhất, gồm báo cáo upstream và phần mở rộng bốn module.
- `run_windows.bat` và `run.sh` cài đủ dependency rồi chạy `app.py` trên cổng 8502.
- Cổng 8501 và launcher riêng cho bản gốc đã được loại bỏ; báo cáo gốc chạy bên trong ứng dụng duy nhất.
- Mã upstream tối thiểu cần cho `ResearchAgent` nằm trong `original_github/` cùng giấy phép MIT. Các notebook, app độc lập và biến thể Colab không tham gia luồng chạy đã được bỏ.

## 2. Yêu cầu môi trường

- Windows 10/11, macOS hoặc Linux.
- Python 3.10 trở lên (khuyến nghị Python 3.11).
- Kết nối Internet để lấy dữ liệu từ DuckDuckGo, Yahoo Finance và tải nội dung nguồn.
- Google Gemini API key để chạy phần phân tích AI (module 3, 4). Có thể lấy key tại [Google AI Studio](https://aistudio.google.com/app/apikey).

## 3. Cài đặt trên Windows

Mở PowerShell tại thư mục vừa giải nén ZIP:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```

Lenh tren goi truc tiep Python trong `.venv`, khong can kich hoat moi truong ao trong PowerShell.

Có thể chạy nhanh bằng cách nhấp đúp `run_windows.bat`.

Nếu gặp lỗi thiếu `langchain-google-genai`, chạy lại `run_windows.bat` để cài đủ dependency, hoặc sửa môi trường thủ công:

```powershell
.\.venv\Scripts\python.exe -m ensurepip --upgrade
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. Cài đặt trên macOS/Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
chmod +x run.sh
./run.sh
```

Hoặc chạy trực tiếp:

```bash
streamlit run app.py --server.port 8502
```

## 5. Cấu hình API key

Có hai cách:

1. Nhập Gemini API key tại sidebar khi ứng dụng đang chạy. Đây là cách thuận tiện cho demo.
2. Mở `.env`, điền `GOOGLE_API_KEY=...` và tùy chọn `GEMINI_MODEL=gemini-3.1-flash-lite`.

Không đưa API key thật lên GitHub hoặc chia sẻ ZIP có chứa key. File `.env` đã được đưa vào `.gitignore`.

## 6. Kịch bản demo đề xuất

1. Nhập ticker (ví dụ `NVDA`, `AAPL`, `MSFT`, `TSLA`) tại sidebar.
2. Mở **Data Acquisition & Search**, chạy thu thập và giải thích bốn tầng search, tài liệu trùng, Duplicate Rate và thời gian.
3. Mở **Dynamic RAG**, nhập câu hỏi cụ thể, chọn Top-K và chỉ ra Similarity Score, URL, Citation ID của từng đoạn.
4. Mở **Multi-Persona Analysis**, chạy ba góc nhìn và giải thích các luận điểm đối lập, phản biện, ECR/RCC.
5. Mở **Quant Engine & Lead Analyst**, chạy toàn bộ pipeline. Kết quả hiển thị báo cáo upstream gốc trước, sau đó Quant Metrics, các persona có cấu trúc, Consensus Rating và báo cáo mở rộng.
6. Tab **Upstream Results** trong pipeline đầy đủ giữ các báo cáo gốc, dữ liệu tài chính, nguồn và thao tác feedback. **Analysis history** cho phép xem lại hoặc xóa các lượt trong phiên.

Nên chạy module 1 trước để dữ liệu được cache trong phiên. Module 2 và 3 sẽ tái sử dụng tập tài liệu đó khi ticker không đổi. Module 4 tự chạy pipeline độc lập để bảo đảm có thể demo riêng.

## 7. Kiểm thử

```bash
pytest -q
```

Bộ test chạy offline, giả lập LLM, search và Yahoo Finance. Test không xác nhận nhà cung cấp dữ liệu trực tuyến luôn hoạt động; khi demo cần kiểm tra kết nối Internet và API key thực tế.

## 8. Các lưu ý kỹ thuật

- `requirements.txt` cài các gói dùng chung, LangChain/FAISS cho upstream `ResearchAgent`, và tùy chọn sentence-transformers để bật vector/hybrid retrieval. Phần RAG mở rộng mặc định chạy **hybrid** (BM25 + FAISS, gộp bằng RRF) vì cho độ sạch và độ phủ tốt hơn chỉ BM25; đặt `USE_LOCAL_EMBEDDINGS=false` để dùng cấu hình nhẹ chỉ BM25. Lần đầu chạy có thể tải embedding model. Nếu khởi tạo vector model thất bại, phần RAG mở rộng sẽ fallback về BM25; báo cáo upstream vẫn cần các dependency đầy đủ.
- Lệnh chạy đầy đủ luôn gọi pipeline upstream và phần phân tích mở rộng; do đó cần `requirements.txt`, không có chế độ cài nhẹ cho launcher một ứng dụng.
- `Duplicate Rate` được tính trên số tài liệu liên quan trước khi khử trùng lặp: `(exact duplicates + near duplicates) / relevant documents`.
- `Similarity Score` là điểm xếp hạng được chuẩn hóa tương đối trong một truy vấn, không phải xác suất đúng hay cosine similarity tuyệt đối. Khi dùng BM25, đây là điểm BM25 chuẩn hóa; Hybrid dùng Reciprocal Rank Fusion. Mỗi context header giữ ticker, tiêu đề, tầng tìm kiếm, ngày đăng và URL để không mất metadata khi truy xuất.
- Cross-debate mặc định chạy Market Investor và Value Investor trước, sau đó mới gọi Devil's Advocate với các claim ID của Market Investor. `DEBATE_MODE=parallel` chỉ nên dùng khi ưu tiên tốc độ hơn phản biện claim-linked.
- Moat radar hiển thị điểm 0–5 do Value Investor trả về theo năm chiều. Đây là đánh giá định tính của mô hình trên bằng chứng được truy xuất, không phải chỉ số định lượng đã kiểm chứng độc lập.
- Chưa công bố Precision@K/Recall@K so sánh hai phiên bản: cần bộ câu hỏi và tài liệu liên quan được gán nhãn chuẩn. Similarity Score và Citation Audit hiện có không thay thế được đánh giá retrieval có ground truth.
- Source reliability, Quant Score và Evidence Confidence là heuristic có thể giải thích, không phải xác suất chính xác hoặc mô hình định giá chuyên nghiệp.
- Dữ liệu web, Yahoo Finance và Gemini có thể thiếu, thay đổi schema hoặc giới hạn tốc độ. Hệ thống ưu tiên fail-soft và hiển thị cảnh báo thay vì khẳng định dữ liệu không tồn tại.
- Công cụ phục vụ nghiên cứu/giáo dục, không phải tư vấn đầu tư. Người dùng cần tự kiểm tra nguồn gốc và thời điểm dữ liệu trước khi đưa ra quyết định.

## 9. Cấu trúc dự án

```text
app.py
core/                         Shared models, LLM, cache, logging and UI
config/                       Central settings
src/data/                     Data acquisition, search tiers and deduplication
src/rag/                      Dynamic retrieval and citation audit
src/analysis/                 Three personas, debate and evidence audit
src/integration/              Quant engine, orchestration, dashboard and demos
tests/                        Offline unit and integration tests
original_github/               Minimal upstream ResearchAgent/tools + MIT license
docs/                         Architecture and module ownership
```

## 10. Nguồn gốc và giấy phép

Các module upstream cần để chạy `ResearchAgent` được giữ trong `original_github/`; tài liệu/notebook và ứng dụng standalone không dùng trong luồng tích hợp đã được bỏ. Dự án gốc do Erik Taylor phát hành theo MIT License; xem `original_github/LICENSE` và repository [eriktaylor/ai-agent-moat](https://github.com/eriktaylor/ai-agent-moat). Bốn module phát triển riêng nằm dưới `src/data/`, `src/rag/`, `src/analysis/` và `src/integration/`.
