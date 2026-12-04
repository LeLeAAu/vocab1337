# Học nhanh và Nhớ lâu

Chọn trong **Cài đặt → Chế độ ôn flashcard** để áp dụng cho mọi bài học. Ứng dụng dùng **Học nhanh** khi chưa có lựa chọn chung. Tiến độ được lưu riêng cho từng bài học.

## Độ khó của flashcard

Ứng dụng tự chọn dạng thẻ từ điểm Học nhanh hoặc mức quy đổi từ độ ổn định FSRS. Dưới 2 điểm thì lật thẻ, từ 2 đến dưới 3 thì nhìn từ và nhập nghĩa, từ 3 đến dưới 5 thì nghe và gõ từ tiếng Anh, từ 5 trở lên thì nghe và nhập nghĩa. Thẻ chưa có nghĩa tiếng Việt dùng dạng lật hoặc gõ từ tiếng Anh.

Sau khi lật thẻ, nhập đúng hoặc chọn **Xem đáp án**, bạn có thể chọn **Quên hẳn**, **Mơ hồ**, **Nhớ được**, **Quá dễ** hoặc **Bỏ qua**. App lưu mức bạn chọn một lần mỗi thẻ. Phím Enter sau khi xem đáp án tương ứng với **Bỏ qua** trong phiên tính điểm.

Trong **Cài đặt → Phím tắt**, bạn có thể dùng cùng một phím cho **Xem đáp án** ở mặt trước và **Quên hẳn** ở mặt sau. Nếu hai thao tác cùng hoạt động, thông báo khi lưu sẽ chỉ rõ chúng trùng ở đâu.

## Học nhanh

- **Nhớ được** hoặc **Quá dễ** cộng 1 điểm. **Mơ hồ** giữ điểm. **Quên hẳn** trừ 1 điểm. Điểm nằm trong khoảng 0–6.
- Thẻ đủ điều kiện được chấm lại sau 5 thẻ khác nhau trong cùng bài, hoặc sau 5 phút. Bài có ít từ dùng số thẻ xen giữa thấp hơn. Màn hình cuối phiên cho biết giờ ôn tiếp theo và có thể mở lượt luyện không tính điểm ngay. Nút **Ôn các thẻ đã bỏ qua** xuất hiện khi phiên còn thẻ đã bỏ qua có thể ôn.
- Thẻ đạt 6 điểm hoàn thành vòng Học nhanh. Điểm đổi khi có lượt ôn, dựa trên lượt trả lời hoặc tự đánh giá.

## Nhớ lâu

FSRS dùng bốn mức **Quên hẳn, Mơ hồ, Nhớ được, Quá dễ** với mục tiêu ghi nhớ 90%. Màn hình bài học đếm các thẻ đến hạn hôm nay. Phiên ôn mở các thẻ đã tới giờ và hiển thị thời điểm đến hạn kế tiếp.

FSRS tính thời điểm ôn tiếp theo. Thanh tiến trình và độ khó dùng **Điểm nhớ** từ 0 đến 6, tính từ các lần ôn có chấm điểm:

`Điểm nhớ = Điểm tích lũy × min(1, Xác suất nhớ FSRS / 0,90)`

Điểm tích lũy bắt đầu ở 0 và nằm trong khoảng 0–6. Sau mỗi lần đánh giá:

| Đánh giá | Mức thay đổi |
|---|---:|
| Quên hẳn | −2 |
| Mơ hồ | +0,5 × khoảng cách |
| Nhớ được | +1,5 × khoảng cách |
| Quá dễ | +2 × khoảng cách |
| Bỏ qua | 0 |

Hệ số khoảng cách là số ngày kể từ lần đánh giá trước, tối đa 1. Lần đánh giá đầu tiên dùng hệ số 1. Vì vậy, mười phút sau một lần đánh giá chỉ mang về `10 / 1440` phần mức cộng. Xác suất nhớ dùng đường cong FSRS với số ngày kể từ lần nhớ được gần nhất và độ ổn định của thẻ. **Quên hẳn** trừ điểm ngay và đưa thẻ vào lịch học lại. **Bỏ qua** giữ điểm và ngày ôn. Các lượt luyện không tính điểm chỉ tăng số lượt đã học.

Ví dụ, một lần **Quá dễ** cho tối đa **2/6**. Ba lần **Quá dễ** cách nhau ít nhất một ngày có thể đạt **6/6**. Khi xác suất nhớ giảm dưới 90%, điểm nhớ giảm theo. Thanh của bài hiển thị trung bình điểm các thẻ. Một thẻ được tính thành thạo khi đạt 6/6 và đã qua bước học hoặc học lại của FSRS.

## Luyện không tính điểm

Chọn **Luyện không tính điểm** khi bắt đầu flashcard hoặc ở cuối phiên ôn để luyện bất kỳ thẻ nào trong bài. Một lượt được ghi nhận khi bạn tự đánh giá hoặc chọn **Tiếp theo** sau khi lật thẻ. Điểm và lịch FSRS được giữ nguyên. Thanh tiến độ trong lượt luyện hiển thị số từ đã luyện trong vòng hiện tại.

## Đổi giữa hai chế độ

Mỗi lượt ôn được lưu một lần cùng thời điểm, mức đánh giá và dạng bài. Khi khởi tạo FSRS, ứng dụng dùng lại các lượt đã lưu. Các lượt Học nhanh tiếp theo cũng cập nhật lịch FSRS đã khởi tạo. Điểm Học nhanh thay đổi theo các lượt Học nhanh.

Với thẻ cũ chỉ có điểm tổng, ứng dụng dùng bảng sau để ước tính độ ổn định và xếp thẻ vào lượt ôn xác nhận ngay. Khi thẻ chưa có tiến độ Học nhanh, mức quy đổi từ FSRS là mốc cao nhất đạt được trong bảng, giới hạn bởi phần nguyên của Điểm nhớ.

| Điểm | Độ ổn định tối thiểu |
|---:|---:|
| 0 | Dưới 0,5 ngày hoặc chưa có dữ liệu |
| 1 | 0,5 ngày |
| 2 | 1 ngày |
| 3 | 2 ngày |
| 4 | 4 ngày |
| 5 | 7 ngày |
| 6 | 14 ngày |
