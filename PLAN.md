# Kế hoạch xây dựng trợ lý luật giao thông Việt Nam trên ô tô

Tài liệu đi kèm: [Báo cáo tiến độ và kết quả kiểm tra](BAO_CAO_TIEN_DO.md) · [Tóm tắt quy trình dễ hiểu](TOM_TAT_QUY_TRINH.md). Cập nhật hai tài liệu sau mỗi phần việc; khi hoàn tất dự án, bổ sung kết quả demo, holdout, cấu hình và phạm vi hỗ trợ thực tế.

## Điểm xuất phát

Corpus v1 có 5 PDF, 4 văn bản đã parse, 3 bộ chunk và 30 câu retrieval một bước. Có thể kiểm tra liên kết giữa nhãn và trang bằng `python3 evaluation/validate_test.py`. Lệnh này đã chạy thành công cho 30/30 câu. Kết quả dưới đây lấy từ `evaluation/chunking_results_token_v1.json`, dùng BGE-M3 và tìm kiếm dense chính xác.

| Chunker | Số chunk | Hit@1 | Hit@5 | nDCG@10 | Tìm kiếm trung bình, ms |
|---|---:|---:|---:|---:|---:|
| Fixed | 496 | 30,0% | 66,7% | 0,492 | 0,363 |
| Recursive | 749 | 16,7% | 63,3% | 0,401 | 2,116 |
| Legal | 1.573 | 50,0% | 100% | 0,728 | 5,715 |

Dùng `chunking/legal_chunking.py` làm ứng viên đầu tiên. Benchmark hiện chấm theo văn bản và chuỗi anchor. Đồng hồ chỉ bao quanh phép nhân vector và xếp hạng sau khi đã có embedding của câu hỏi. Vì vậy cần đo lại trên câu nhiều căn cứ, đo cả độ trễ từ lúc hỏi đến lúc nhận câu trả lời. Crawler hiện có import, tải PDF, khám phá link và lưu lịch sử snapshot; trạng thái chi tiết ở cuối plan.

## 1. Grill — chốt các quyết định có thể làm đổi thiết kế

**Đã chốt với chủ dự án:** phát clip dashcam, nhập câu hỏi bằng chữ, chạy trên laptop RAM 8 GB có GPU và có mạng. Khi thiếu tình tiết, hỏi lại trước khi nêu mức phạt. Loại GPU, VRAM và mức trễ thực tế sẽ ghi khi benchmark. Ngưỡng 3 giây là mục tiêu thử nghiệm.

Agent đọc các tệp trên trước khi hỏi. Ghi câu trả lời, giả định còn mở và tiêu chí bị ảnh hưởng vào spec. Có thể phát triển bộ kiểm thử văn bản trong khi chờ thông số thiết bị.

| Câu cần hỏi chủ dự án | Giả định để lập kế hoạch | Quyết định phụ thuộc |
|---|---|---|
| MVP hỗ trợ người lái loại xe nào, ở đâu, tra cứu cho ngày nào? | Người lái ô tô tại Việt Nam. Dùng ngày tình huống nếu có, mặc định ngày hỏi cho tình huống hiện tại. | Bộ luật, phiên bản điều khoản, nhóm câu test |
| Demo dùng camera trực tiếp hay clip? Người dùng hỏi bằng chữ hay giọng nói? | Clip có timestamp phát lại như luồng dashcam và câu hỏi tiếng Việt bằng chữ. | Adapter camera trực tiếp, ASR/TTS và phép đo độ trễ âm thanh nếu được yêu cầu |
| “Biển này” ám chỉ biển nào khi có nhiều biển, biển phụ hoặc biển vừa ra khỏi hình? | Dùng sự kiện biển gần thời điểm hỏi và gắn cùng hướng/làn nếu xác định được. Khi còn hai cách hiểu, hỏi lại bằng mô tả ngắn. | Cửa sổ thời gian, dữ liệu gán nhãn, ngưỡng tin cậy |
| Thiết bị đích, RAM, GPU, mạng và thời gian chờ chấp nhận được là gì? | Đo trên máy demo có ghi cấu hình. Tạm lấy p95 ≤ 3 giây từ lúc nhận câu hỏi đến câu trả lời ngắn hoàn chỉnh khi chạy ấm. | Vị trí chạy mô hình, kích thước index, ngân sách rerank và chế độ mất mạng |
| Có clip nào được phép sử dụng? Ai duyệt nhãn và căn cứ pháp lý? | Dùng clip được cấp quyền, giữ clip kiểm thử theo chuyến riêng. Người am hiểu pháp luật duyệt các ca mức phạt và sửa đổi. | Phạm vi biển được công bố hỗ trợ và điều kiện phát hành |

**Đầu ra của grill** là một kịch bản demo đã thống nhất, danh sách biển/hành vi trong MVP, phần cứng và bộ tiêu chí nghiệm thu. Nếu thiết bị chưa chốt, ghi kết quả thử nghiệm kèm cấu hình máy đo.

## 2. Spec — mô tả hành vi trước khi chọn mô hình

| Tình huống | Hành vi quan sát được | Căn cứ phải lưu |
|---|---|---|
| Người dùng hỏi luật bằng chữ | Trả lời ngắn bằng tiếng Việt, nêu điều kiện áp dụng và cho mở đúng đoạn nguồn. | Văn bản, điều/khoản/điểm hoặc mục phụ lục, trang, URL và phiên bản áp dụng tại ngày hỏi |
| “Biển này là gì?” khi có một biển rõ | Gắn câu hỏi với sự kiện biển đúng timestamp. Trả tên, ý nghĩa và giải thích hành vi nào có thể bị xử phạt. Nếu đủ dữ kiện, nêu khung phạt có điều kiện. | Hai nhóm bằng chứng riêng cho ý nghĩa biển và cho chế tài nếu nêu mức phạt |
| Biển rõ, còn thiếu tình tiết để tính phạt | Trả phần ý nghĩa đã xác minh. Hỏi đúng dữ kiện làm thay đổi kết quả, ví dụ mức vượt tốc độ. | Dữ kiện đã biết, dữ kiện còn thiếu và căn cứ của phần đã trả |
| Hai biển khả dĩ, ảnh mờ, biển phụ khó đọc hoặc sự kiện quá cũ | Hỏi người dùng đang nói tới biển nào hoặc báo chưa nhận diện được. | Timestamp, danh sách ứng viên, lý do hỏi lại |
| Phiên bản văn bản xung đột hoặc mất mạng | Dùng snapshot cục bộ nếu đã kiểm chứng cho ngày cần tra. Khi thiếu nguồn, chỉ trả phần đủ bằng chứng và ghi rõ phần chưa xác minh. | Ngày tra cứu, phiên bản snapshot, trạng thái truy xuất |

**Hợp đồng tối thiểu.** Đầu vào gồm câu hỏi, thời điểm hỏi, ngày tình huống, loại xe và sự kiện biển nếu có. Sự kiện gồm ID, khoảng thời gian, mã biển ứng viên, độ tin cậy, giá trị đọc được và biển phụ liên quan. Đầu ra gồm trạng thái `answered | partial | clarify | insufficient_evidence`, câu trả lời, dữ kiện còn thiếu và danh sách căn cứ theo từng nhận định. Tiền phạt lưu thành cận dưới, cận trên, đơn vị, hành vi, đối tượng và ngày áp dụng. Có thể trả nhiều trường hợp nếu người dùng hỏi so sánh.

**Luồng xử lý.** Crawl → lưu snapshot → parse/OCR → tách đơn vị pháp lý và gắn hiệu lực → chunk → index. Khi phục vụ, câu hỏi chữ đi thẳng vào truy xuất. Câu hỏi về camera đi qua nhận diện, đọc số/biển phụ và chọn sự kiện trước. Với câu hỏi có chế tài, truy xuất ý nghĩa biển và điều khoản xử phạt theo hành vi, hợp nhất bằng chứng, kiểm tra hiệu lực rồi mới sinh câu trả lời. Hình ảnh một biển chỉ xác nhận biển xuất hiện. Kết luận về hành vi của xe cần dữ kiện riêng.

## 3. Ticket — giao theo phụ thuộc và đầu ra

| ID | Phụ thuộc | Việc giao cho Agent | Bằng chứng để đóng ticket |
|---|---|---|---|
| T01 | Grill | Chốt spec, schema và ví dụ cho năm tình huống trên. | Mỗi tình huống có input, output mong đợi, trường bắt buộc và trường được phép thiếu. |
| T02 | T01 | Xây crawler từ danh mục văn bản chính thức. Theo link bản gốc và văn bản sửa đổi, lưu URL nguồn, bản tải, hash, ngày lấy và lịch sử hiệu lực. Dùng retry có giới hạn, cache và import lại được 5 PDF đang có. | Fixture tải lần đầu, tải lại, lỗi giữa chừng và nguồn đổi nội dung. Chạy lại cùng snapshot giữ nguyên số phiên bản. Đối chiếu được từng tài liệu trong danh mục MVP. |
| T03 | T02 | Mở rộng `parser/pdf_parser.py` để truy vết từ câu chữ về trang PDF gốc, kể cả PDF nhiều phần và trang cần OCR. Chuẩn hóa ID điều khoản và khoảng hiệu lực tới cấp điểm bị sửa. | Trang qua ranh giới hai tệp, bảng/phụ lục và điều khoản trước/sau sửa đổi khớp bản gốc trên mẫu đã duyệt. |
| T04 | T01, snapshot T02 | Xây bộ câu hỏi, bằng chứng chuẩn, clip và công cụ chấm theo mục bên dưới. Kế thừa 30 câu v1 làm regression. | Validator phát hiện nhãn sai trang, sửa đổi sai ngày và ca multi-hop thiếu căn cứ. Ca có chủ đích thiếu bằng chứng vẫn hợp lệ. |
| T05 | T03–T04 | Chạy lại fixed, recursive, legal trên cùng corpus. Thử bổ sung ngữ cảnh khoản cha khi đoạn con thiếu chủ thể hoặc khung tiền. | Bảng chất lượng, kích thước, thời gian index, p95 và lỗi điển hình theo từng nhóm câu. Chốt chunker bằng quy tắc chọn bên dưới. |
| T06 | T05 | Dựng index có lọc phiên bản. Đo exact lookup mã biển, BM25, dense exact, dense HNSW và hybrid. | Cùng corpus, cùng nhãn và bộ lọc. Đo recall của HNSW so với exact và recall căn cứ so với nhãn. Kiểm tra đổi snapshot vẫn truy được ngày cũ. |
| T07 | T06 | Thử cross-encoder đa ngôn ngữ trên ứng viên hybrid, giữ nguyên tập ứng viên khi so với phương án tắt rerank. | Bảng trước/sau cho nDCG@5, đủ căn cứ trong top 5 và p95 tăng thêm. Ghi quyết định bật/tắt. |
| T08 | T03–T04, T06 | Xây luồng hỏi đáp, lấy hai nhóm căn cứ khi cần, kiểm tra số tiền, thời điểm, loại xe và liên kết từng nhận định với nguồn. | Test đúng hạn mức, thiếu dữ kiện, nguồn xung đột, ngoại lệ và câu ngoài corpus. Kiểm tra được lý do trả một phần hoặc hỏi lại. |
| T09 | T01, T04 | Thu/gán nhãn clip, thử detector biển + classifier/OCR trên crop, gộp phát hiện giữa các frame thành sự kiện. | Báo cáo theo mã biển, ban đêm, biển nhỏ, biển phụ, nhiều biển. Có test gắn sự kiện với câu hỏi ngay sau khi biển ra khỏi hình. |
| T10 | T07–T09 | Nối hai luồng vào một giao diện demo có đường dẫn mở nguồn. Đưa clip qua đúng adapter sự kiện dự kiến dùng cho camera. | Replay từ đầu tới cuối với một biển rõ, nhiều biển, thiếu căn cứ phạt và mất mạng. Ghi trace cùng latency từng công đoạn. |
| T11 | T10 | Chạy holdout đã khóa, review lỗi nghiêm trọng, tái lập benchmark và chốt cấu hình. | Báo cáo có snapshot, phiên bản model, cấu hình máy, lệnh chạy, kết quả từng ca và quyết định phát hành. |

**Nguồn crawl.** Bắt đầu từ danh mục CSDL quốc gia về văn bản pháp luật. Xác minh số hiệu, văn bản gốc, văn bản sửa đổi và hiệu lực từng phần trước khi đưa dữ liệu đang có vào index phục vụ. Gắn trạng thái chờ duyệt cho trường hợp chưa xác minh được. [Hướng dẫn CSDL văn bản pháp luật Trung ương](https://vbpl.moj.gov.vn/huongdan/csdlvbpltrunguong.htm)

**Vector database.** Đề xuất PostgreSQL + pgvector cho MVP có máy chủ hoặc máy demo cục bộ. Có thể lưu quan hệ sửa đổi, khoảng hiệu lực và vector trong cùng cơ sở dữ liệu. Giữ phép tìm dense exact hiện có làm đối chứng. Nếu phần truy xuất hỗn hợp hoặc quy mô index trở thành nút thắt, đưa Qdrant vào cùng benchmark với cùng embedding và bộ lọc. Nếu bắt buộc chạy hoàn toàn trên thiết bị, đo RAM và khả năng khởi động trên thiết bị trước khi chốt cách triển khai. [pgvector](https://github.com/pgvector/pgvector) · [Qdrant hybrid queries](https://qdrant.tech/documentation/search/hybrid-queries/)

**Thí nghiệm tìm kiếm.** Giữ cách chuẩn hóa tiếng Việt và mã biển nhất quán. Với mã biển, so khớp chính xác trên `primary_sign_codes` để tránh ưu tiên đoạn chỉ nhắc đến mã. Với câu tự nhiên, thử BM25 và dense BGE-M3 riêng, rồi hợp hạng bằng Reciprocal Rank Fusion. Lấy cùng top 20 ứng viên hybrid, so sánh lấy thẳng top 5 với rerank xuống top 5. Chạy thêm nhóm câu cần cả ý nghĩa biển, hành vi và văn bản sửa đổi để phát hiện việc rerank đẩy mất căn cứ thứ hai.

## 4. TDD — viết test trước cho từng ticket

1. **Red.** Chọn một dòng nghiệm thu. Viết fixture nhỏ có nguồn và kết quả kỳ vọng. Chạy test, ghi nguyên nhân thất bại. Ví dụ với T08, fixture có bằng chứng về biển và thiếu dữ kiện quyết định khung phạt. Kỳ vọng trả được ý nghĩa, hỏi đúng dữ kiện và để trống số tiền.
2. **Green.** Viết thay đổi nhỏ nhất để test đạt khi chạy qua đúng điểm vào của hệ thống. Với T08, chạy cùng hàm xử lý câu hỏi dùng cho demo. Dùng fixture cố định cho kết quả OCR/truy xuất ở unit test. Chạy thêm integration test với index và mô hình thực.
3. **Refactor.** Chạy regression v1, test của ticket và tập dev bị ảnh hưởng. Ghi lệnh tái lập, số liệu trước/sau và ít nhất một ca thất bại còn lại nếu có. Mỗi lỗi được reviewer xác nhận trở thành một regression test.

### Thiết kế tập test

- Tách tập **theo tình huống, họ điều khoản và chuyến xe** trước khi tạo biến thể. Câu diễn đạt lại cùng nguồn và frame liền nhau thuộc cùng split. Giữ riêng tập phát triển để chỉnh ngưỡng và holdout để review. Nếu một lỗi holdout được dùng để chỉnh hệ thống, bổ sung ca độc lập cho lần đánh giá kế tiếp.
- Mốc khởi đầu đề xuất là 120 tình huống văn bản mới chia đều cho bốn nhóm chính gồm tra cứu trực tiếp, nối biển với chế tài, phiên bản theo ngày, và thiếu dữ kiện/ngoài phạm vi. Gắn thêm nhãn câu khẩu ngữ, không dấu, ngoại lệ và loại xe. Chuẩn bị 40 đoạn dashcam có quyền sử dụng, phủ biển rõ, mờ/đêm, nhiều biển/biển phụ và đoạn không có biển. Chốt tỷ lệ dev/holdout và công bố số mẫu mỗi nhóm trước khi chọn mô hình.
- Mỗi ca văn bản có ID, câu hỏi, thời điểm, sự kiện/loại xe, trạng thái mong đợi, tập **đơn vị bằng chứng** bắt buộc, các nguồn tương đương được chấp nhận, câu trả lời tham chiếu và nhận định bị cấm. Mỗi ca clip có chuyến, timestamp hỏi, hộp bao, mã biển, nội dung số/biển phụ, track và sự kiện được nhắc tới. Hai người gán nhãn độc lập trên nhóm khó, ghi bất đồng và người duyệt quyết định trước khi khóa tập.
- **Fixture nhiều bước mẫu.** Clip có biển giới hạn tốc độ đọc rõ, người hỏi muốn biết ý nghĩa và tiền phạt, chưa cho biết tốc độ thực tế. Kỳ vọng chọn đúng biển và giải nghĩa có nguồn, sau đó hỏi tốc độ thực tế. Biến thể bổ sung đủ tình tiết phải trả đúng khung đã được duyệt và dẫn cả căn cứ về biển lẫn chế tài. Biến thể đổi ngày qua mốc sửa đổi chỉ đổi kết quả nếu điều khoản liên quan đổi hiệu lực.

### Đo theo công đoạn

| Công đoạn | Tập đối chứng | Phép đo và quyết định |
|---|---|---|
| Crawl / cập nhật | Danh mục nguồn và các lần đổi phiên bản đã biết | Tỷ lệ thu đủ tài liệu, đúng hash, phát hiện bản mới, số bản trùng, thời gian từ khi nguồn đổi tới khi có snapshot duyệt. |
| Parse / OCR / hiệu lực | Trang và điều khoản được đối chiếu thủ công | Độ chính xác trang/trích đoạn, tỷ lệ lỗi ký tự OCR, độ chính xác số tiền/mã biển và phiên bản chọn đúng theo ngày. |
| Chunk | Đoạn chứng cứ chuẩn gắn với đơn vị pháp lý | Tỷ lệ giữ đủ chủ thể–hành vi–khung phạt trong ngữ cảnh cấp cho model, số token, số chunk, dung lượng index và thời gian tạo. |
| Search | Nhãn theo đơn vị bằng chứng, dùng chung cho mọi chunker | Hit@k cho một căn cứ, Recall@k theo số đơn vị bắt buộc tìm được, MRR@10 cho vị trí đáp án đầu, nDCG@k cho thứ hạng. Với multi-hop, đo tỷ lệ câu tìm đủ **tất cả** căn cứ trong top k. Các chunk overlap cùng căn cứ chỉ tính một lần. |
| Rerank | Cùng 20 ứng viên trên từng câu | So nDCG@5, tỷ lệ đủ căn cứ@5, số ca mất căn cứ quan trọng và p50/p95 của bước rerank. |
| Thị giác / chọn sự kiện | Clip có nhãn theo frame và sự kiện | mAP@0.5:0.95 cho hộp bao, macro-F1 cho mã biển, exact match cho số/biển phụ, tỷ lệ chọn đúng sự kiện tại thời điểm hỏi, tỷ lệ nhận nhầm trên clip không có biển và FPS trên máy đích. |
| Sinh câu trả lời | Đáp án và rubric do người duyệt lập | Chấm riêng tính đúng của nhận định, tỷ lệ nhận định được nguồn hỗ trợ, tỷ lệ nhận định pháp lý có trích dẫn, exact match hai cận tiền + đối tượng + ngày, precision/recall khi hỏi lại hoặc từ chối. Dùng người duyệt phân xử lỗi pháp lý. |
| Đầu cuối | Câu hỏi chữ và cùng câu hỏi gắn clip | Tỷ lệ hoàn thành đúng toàn bộ tình huống, p50/p95 từ lúc hỏi đến câu trả lời, độ trễ phát hiện biển, RAM đỉnh và chi phí/câu. Replay thêm trường hợp nguồn hoặc camera gián đoạn. |

**Quy tắc so sánh.** Khóa corpus, split, model revision, ngân sách context, phần cứng và tải đồng thời. Mỗi vòng chỉ đổi một yếu tố. Ghi thời gian tạo index riêng, đo cả cold start lẫn warm sau warm-up, lặp mỗi cấu hình ít nhất ba lượt. Báo n/N, chênh lệch trên cùng câu và khoảng tin cậy bootstrap theo tình huống hoặc chuyến khi đủ mẫu. Ưu tiên cấu hình đạt tiêu chí pháp lý và đủ căn cứ, sau đó chọn p95 thấp hơn. Chỉ bật rerank nếu cải thiện chất lượng trên dev, còn nằm trong ngân sách latency và không làm xuất hiện lỗi pháp lý nghiêm trọng.

## 5. Review — quyết định có thể demo và phát hành phần nào

Các mốc sau là **đề xuất để chốt ở grill**, dùng cùng số lượng mẫu thực tế trong báo cáo.

- **Độ đúng pháp lý.** Trên toàn bộ ca holdout có nêu mức phạt, yêu cầu 100% số tiền có căn cứ hỗ trợ đúng hành vi, đối tượng và ngày áp dụng. Một ca bịa số tiền, dẫn sai mức hoặc khẳng định xe đã vi phạm chỉ từ hình biển sẽ chặn phát hành tính năng liên quan. Reviewer mở đúng trang nguồn và kiểm tra từng ca này.
- **Độ hữu dụng.** Mục tiêu ≥ 90% câu multi-hop có đủ căn cứ trong top 5, ≥ 90% ca đủ dữ kiện trả lời đúng trọn vẹn, ≥ 90% ca thiếu dữ kiện thực hiện đúng hành vi hỏi lại/trả một phần. Công bố cả số câu đã trả lời để tránh hệ thống đạt điểm bằng cách luôn từ chối.
- **Dashcam và độ trễ.** Mục tiêu ≥ 90% chọn đúng sự kiện trên ca có thể phân giải, báo riêng kết quả nhóm mơ hồ. Kiểm tra p95 đầu cuối trên thiết bị và mức tải đã chốt. Ghi nhận lỗi theo lớp biển, tình trạng ánh sáng và tốc độ xử lý.
- **Bàn giao.** Cung cấp lệnh chạy từ snapshot đến demo, báo cáo ablation, kết quả holdout theo nhóm, ví dụ đúng/sai kèm trace và danh sách phạm vi được hỗ trợ. Khi một ngưỡng trượt, mở lại ticket của công đoạn gây lỗi và chạy regression tương ứng. Kết quả zero lỗi chỉ mô tả tập đã đo.

**Trạng thái triển khai**

### T01 — đã có schema và năm ví dụ nghiệm thu (10/12/2026)

`agent/contracts.py` cung cấp JSON Schema v1 (`INPUT_SCHEMA`, `OUTPUT_SCHEMA`), `normalize_request` và `validate_response`. `tests/fixtures/contract_cases.json` chứa đủ input/output cho năm tình huống Spec: tra cứu chữ, một biển rõ, thiếu tốc độ, nhiều biển khả dĩ và mất mạng không có snapshot đã duyệt. Đây là fixture hợp đồng, **không phải nhãn pháp lý đã được reviewer duyệt**. Schema không thay thế bước kiểm tra nội dung nguồn ở T08.

Đầu vào bắt buộc có `schema_version`, `question` và `asked_at` có múi giờ. Có thể thiếu `situation_date`, `vehicle_type`, `question_time_s`, `sign_events` và `facts`. Bộ chuẩn hóa mặc định loại xe `car`, ngày tình huống theo ngày Việt Nam của **timestamp hỏi được truyền vào**, không lấy đồng hồ máy chạy. Khi truyền sự kiện, phải có timestamp clip; từng sự kiện có ID, khoảng thời gian, danh sách mã ứng viên/độ tin cậy/giá trị/biển phụ; làn và hướng được phép `null`.

Đầu ra luôn có trạng thái, câu trả lời, ngày áp dụng, `missing_facts`, `claims`, `fines` và `trace`. Từng nhận định có ID, loại và nguồn ghi đơn vị pháp lý, snapshot, file, trang PDF gốc, URL, trích đoạn và khoảng hiệu lực `[valid_from, valid_to)`. `valid_to` được phép `null`. `fines` là mảng để hỗ trợ câu so sánh; không có mức phạt thì trả `[]`. Mỗi khung có hai cận VND, hành vi, loại xe, đối tượng, ngày áp dụng, điều kiện và ID nhận định chế tài. Nếu gắn sự kiện camera và nêu tiền phạt, hợp đồng yêu cầu cả căn cứ ý nghĩa biển lẫn chế tài. Bộ kiểm tra bắt lỗi ngày không khớp, nguồn hết hiệu lực tại ngày tình huống, cận tiền đảo, thiếu căn cứ và ID sự kiện không tồn tại.

Ca thiếu tốc độ trả `partial`, giữ ý nghĩa biển có nguồn, hỏi “Khi đó xe chạy bao nhiêu km/h?” và trả `fines: []`. Hai biển chưa phân giải trả `clarify` trước. `agent/speed_question.py` vẫn là helper hẹp đã có trước, chưa phải luồng hỏi đáp hoàn chỉnh của T08.

Giả định còn mở: danh sách biển chính thức được công bố hỗ trợ, clip có quyền sử dụng, người duyệt pháp lý, GPU/VRAM, split dev/holdout và độ trễ trên thiết bị demo. Các mục này ảnh hưởng T04, T05, T09–T11; chưa có kết quả benchmark hay cam kết phát hành từ các unit test hiện tại.

### T02 — đã có crawler và kiểm thử kỹ thuật; còn đối chiếu để đóng ticket

`crawler/catalog.json` liệt kê 5 PDF MVP thuộc 4 tài liệu, phân biệt hai phần NĐ168, URL trang chính thức/link tải, quan hệ sửa đổi và mốc hiệu lực có phạm vi. Ngày xác thực VBHN được ghi riêng, không coi là ngày hiệu lực của mọi điều khoản. Toàn bộ tài liệu vẫn mang trạng thái `pending_review`.

- `crawler.snapshot`: import PDF theo SHA-256, giữ bản cũ, dọn file tạm khi lỗi và sửa blob cache bị hỏng.
- `crawler.discover`: đọc link đính kèm, trang bản gốc và ứng viên văn bản sửa đổi trên các miền chính thức; lưu nguyên HTML và báo cáo theo hash. Chỉ thay link tải khi bộ lọc tên khớp duy nhất; ca mơ hồ/lỗi/đạt giới hạn duyệt được báo rõ. Các link ở sidebar văn bản mới được lọc theo số hiệu. Quan hệ khám phá vẫn chờ duyệt.
- `crawler.fetch`: tải từng tài liệu với timeout, retry có giới hạn, ETag/Last-Modified, giới hạn dung lượng và kiểm tra chữ ký PDF. Lưu blob bất biến theo hash, manifest cập nhật nguyên tử có khóa, lịch sử tải JSONL, lịch sử metadata danh mục và nguồn gốc local/official tách biệt. Tải lỗi giữ snapshot trước; chạy lại không nhân bản phiên bản. Chế độ offline kiểm tra lại hash, **không tự nâng snapshot thành đã duyệt pháp lý**.

Các lệnh chạy từ thư mục gốc repo:

```bash
python3 -m crawler.fetch data/snapshots --mode import
python3 -m crawler.discover data/snapshots
python3 -m crawler.fetch data/snapshots --catalog data/snapshots/catalog.resolved.json
python3 -m crawler.fetch data/snapshots --mode offline
python3 -m agent.contracts
python3 -m unittest discover -s tests -v
python3 evaluation/validate_test.py
```

Kết quả thực tế và hash nằm trong `evaluation/crawler_results_v1.json`; manifest, blob PDF, lịch sử và HTML nguồn nằm trong `data/snapshots/`. Đã import 5/5 PDF cục bộ và tải 5/5 PDF từ Chính phủ/Công báo. QCVN, VBHN và hai phần NĐ168 trùng hash bản cục bộ. NĐ238 tải từ Chính phủ khác hash bản cục bộ; giữ cả hai, chưa thay dữ liệu đã parse/chunk. Hai link tải dạng `tai-ve-van-ban...` NĐ168 trả HTML trong lượt đầu; khám phá link đính kèm trên trang Công báo đã lấy được PDF hợp lệ.

**Chưa đóng T02:** `https://vbpl.vn/` trả HTTP 403 trong môi trường chạy; danh mục hiện là danh mục MVP thủ công từ các trang Chính phủ/Công báo. Chưa xác nhận đủ mọi văn bản sửa đổi trên CSDL VBPL, chưa có người duyệt hiệu lực từng phần và chưa đối chiếu trang của hai bản NĐ238 khác hash. Không coi danh mục này là corpus phục vụ đã xác minh. Thông tin nguồn được đối chiếu tại [trang NĐ168 Công báo](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-168-2024-nd-cp-43733.htm), [Thông tư ban hành QCVN41](https://vanban.chinhphu.vn/?classid=1&docid=211908&pageid=27160), [VBHN55](https://chinhphu.vn/?classid=0&docid=217295&pageid=27160) và [NĐ238](https://vanban.chinhphu.vn/?docid=218613&pageid=27160).

Kiểm tra hiện tại: **26/26 unit/integration test đạt**, **30/30 nhãn retrieval v1 hợp lệ**, **5/5 ví dụ hợp đồng hợp lệ**. Các ca HTTP chạy qua máy chủ fixture cục bộ, gồm tải lần đầu/cache, gián đoạn giữa chừng, retry hết lượt, lỗi 404/HTML, nguồn đổi nội dung, metadata hiệu lực đổi, cache hỏng, nguồn không hợp lệ và một tài liệu lỗi không chặn phần còn lại. Không có benchmark dense/rerank mới. `.venv/bin/python` đang trỏ tới đường dẫn Miniconda không tồn tại trên môi trường này; các lệnh kiểm tra trên dùng `python3` hệ thống (cần `jsonschema` cho hợp đồng).

**Việc tiếp theo theo phụ thuộc:** đối chiếu các điểm còn mở của T02 rồi T03 (parse snapshot, giữ đúng file/trang gốc và xử lý hiệu lực cấp điểm); T04 kế thừa 30 câu v1. T03–T11 chưa được đánh dấu hoàn tất.
