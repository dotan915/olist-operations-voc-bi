# Gắn nhãn mẫu chuẩn Olist

Mở `ground_truth_150_raw.csv` bằng trình đọc CSV hỗ trợ UTF-8. Đọc `review_comment_message` và điền đúng một mã vào `true_root_cause` cho từng dòng. Lưu bản đã điền dưới tên `ground_truth_150_labeled.csv` trong thư mục này.

Nếu review nêu nhiều vấn đề, chọn vấn đề mà khách hàng mô tả là chính. Giữ nguyên nội dung review và mã đơn hàng.

| Mã | Khi nào dùng |
| --- | --- |
| `delivery_delay` | Giao trễ, chờ lâu, hàng thất lạc hoặc chưa giao cả đơn. |
| `wrong_or_missing_item` | Giao sai mẫu, màu, kích cỡ hoặc thiếu món trong đơn. |
| `damaged_or_packaging` | Hàng vỡ, móp, hộp rách hoặc đóng gói kém gây hư hại khi giao. |
| `product_quality_mismatch` | Chất lượng kém, khác mô tả hoặc hỏng khi sử dụng. |
| `cancellation_or_refund` | Hủy đơn, trả hàng hoặc hoàn tiền gặp trục trặc. |
| `seller_or_cs_issue` | Người bán hoặc bộ phận hỗ trợ khó liên hệ, không phản hồi hoặc hỗ trợ kém. |
| `other_or_generic_negative` | Chê chung chung, vấn đề khác hoặc nhận xét tích cực nhẹ ở mức 3 sao. |

## Nguồn nhãn của tập hiện tại

AI đọc từng review và chọn một nhãn chính cho 150 dòng trong `ground_truth_150_labeled.csv`. Khi dùng CSV này để đánh giá, các điểm số phản ánh mức độ đồng thuận với nhãn do AI gán. Tập nhãn do con người xác nhận là một đầu vào riêng.



## Reproduce the saved evaluation sample

Download the reviews CSV with the other files linked in the [README](../README.md).
Run this from the repository root after installing dependencies. It joins the [saved labels](reference_labels_150.csv) to the review text using the original anonymized IDs.

```powershell
@'
import pandas as pd

labels = pd.read_csv("ai_enrichment/reference_labels_150.csv")
reviews = pd.read_csv(
    "data/raw/olist_order_reviews_dataset.csv",
    usecols=["order_id", "review_id", "review_score", "review_comment_message"],
)
keys = ["order_id", "review_id", "review_score"]
reviews = reviews.drop_duplicates(subset=keys, keep=False)
sample = labels.merge(reviews, on=keys, how="left", validate="one_to_one")
if sample["review_comment_message"].isna().any():
    raise ValueError("The Kaggle review archive did not match all reference labels.")
sample.to_csv("ai_enrichment/ground_truth_150_labeled.csv", index=False, encoding="utf-8-sig")
'@ | .\.venv\Scripts\python.exe -
.\.venv\Scripts\python.exe ai_enrichment/02_baseline_regex.py
```
