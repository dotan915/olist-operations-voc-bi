# Olist VoC error analysis

Both evaluations used DeepSeek V4 Pro in non-thinking mode. The 150 saved reference labels match the earlier AI-assigned labels. V2 rules were informed by V1 errors and both prompts were scored on this same sample.

| Method | Accuracy | Macro-F1 | Errors |
| --- | ---: | ---: | ---: |
| Regex baseline | 50.67% | 44.85% | 74 |
| DeepSeek V1 | 92.00% | 90.15% | 12 |
| DeepSeek V2 | 95.33% | 93.40% | 7 |

V2 corrected 7 V1 errors and introduced 2 new disagreements. The few-shot prompt uses illustrative reviews and keeps the seven-category taxonomy.

| Sample | Reference label | V1 prediction | V2 prediction | Evidence and rule |
| ---: | --- | --- | --- | --- |
| 12 | `wrong_or_missing_item` | `delivery_delay` | `delivery_delay` | One identifiable product was missing from a two-product shipment. V2 distinguishes missing lines from an absent shipment. |
| 25 | `delivery_delay` | `cancellation_or_refund` | `cancellation_or_refund` | An item changed to out-of-stock after 30 days. V2 requires evidence of an actual cancellation or refund problem. |
| 51 | `product_quality_mismatch` | `wrong_or_missing_item` | `product_quality_mismatch` | The delivered item differed from the listing and the customer wanted a refund. V2 distinguishes a listing mismatch from the wrong SKU. |
| 92 | `seller_or_cs_issue` | `wrong_or_missing_item` | `seller_or_cs_issue` | The item arrived without its invoice. V2 places invoicing problems under seller or customer service. |
| 134 | `other_or_generic_negative` | `wrong_or_missing_item` | `wrong_or_missing_item` | The customer hoped a top sheet would be released. V2 distinguishes a product suggestion from a confirmed missing item. |

## Remaining disagreements

| Reference | V2 prediction | Count |
| --- | --- | ---: |
| `cancellation_or_refund` | `delivery_delay` | 1 |
| `cancellation_or_refund` | `wrong_or_missing_item` | 1 |
| `delivery_delay` | `cancellation_or_refund` | 1 |
| `other_or_generic_negative` | `wrong_or_missing_item` | 2 |
| `wrong_or_missing_item` | `delivery_delay` | 1 |
| `wrong_or_missing_item` | `product_quality_mismatch` | 1 |

[DeepSeek V1 metrics](evaluation/eval_v1_metrics.json) · [DeepSeek V2 metrics](evaluation/eval_v2_metrics.json)

## Groq continuation

GPT-OSS 120B scored 89.33% accuracy and 81.93% Macro-F1 on the same 150 reviews, using the production batch form of Prompt v2. Groq models helped complete an earlier run during provider quota limits. The final prediction CSV records the response model for each order.

[Groq evaluation metrics](evaluation/eval_v2_groq_metrics.json)

### Provider agreement on the reference sample

The two models assigned the same primary label to 135/150 reviews. DeepSeek matched the reference on 143 and Groq on 134. DeepSeek alone matched on 11 cases, while Groq alone matched on 2.

| Reference label | Groq prediction | Count |
| --- | --- | ---: |
| `cancellation_or_refund` | `seller_or_cs_issue` | 3 |
| `product_quality_mismatch` | `damaged_or_packaging` | 3 |
| `wrong_or_missing_item` | `delivery_delay` | 2 |

Use the response model in the production export when auditing classification differences.

### Quota fallback validation

GPT-OSS 20B scored 88.67% accuracy and 83.29% Macro-F1 on the same reference sample and batch prompt. Both GPT-OSS variants can classify outstanding orders when the other model hits a quota. Existing shards remain valid and carry their original response model.

[GPT-OSS 20B evaluation](evaluation/eval_v2_groq_gpt_oss_20b_metrics.json)

## Current production provenance

The Gemini rerun replaced 3,000 earlier classifications. The published export contains 14,375 rows across the full source history.

| Response model | Published reviews |
| --- | ---: |
| DeepSeek V4 Pro | 6,900 |
| Gemini 4 Hydrogen | 2,115 |
| Gemini Helium | 825 |
| Gemini 3.5 Flash-Lite | 4,535 |

Gemini 4 Hydrogen reached 98.00% accuracy and 97.16% Macro-F1, with three disagreements on the 150 saved reference labels. The rerun used Helium and Flash-Lite when higher-priority models reached quota or service limits. [Hydrogen evaluation](evaluation/eval_v2_gemini_gemini_4_hydrogen_metrics.json) · [Published batch summary](evaluation/batch_v2_summary.json)
