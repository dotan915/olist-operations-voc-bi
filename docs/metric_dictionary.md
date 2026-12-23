# Olist metric dictionary

| Metric | Calculation | Scope |
| --- | --- | --- |
| Total Orders | Distinct `order_id` | Includes every order status in the selected scope. |
| Delivered Orders | Total Orders filtered to `delivered` | Uses recorded order status. |
| GMV | Sum of merchandise value | Uses order-level item totals for overall KPIs and line price for product or seller selections. |
| Total Freight | Sum of freight charged | Uses the same selection and grain rules as GMV. |
| Average Order Value | GMV divided by Total Orders | Returns zero for an empty denominator. |
| On-Time Delivery % | `(Delivered Orders − Late Orders) / Delivered Orders` | The denominator uses delivered status and displays 0% when there are no delivered orders. The rating-gap analysis uses valid delivery dates for both groups. |
| Seller Late Dispatch % | Line rows flagged late divided by total line rows | Measured at order-line grain. The scatter chart includes sellers with at least 20 distinct orders. |
| Avg Review Score | Mean of the retained review scores | A missing score contributes no observation. |
| Low Rating Rate % | Distinct orders rated 1–2 stars divided by distinct rated orders | Review text is optional for both counts. |
| GMV at Risk | GMV attached to orders rated 1–2 stars | Represents merchandise exposure associated with low ratings. |
| AI Eligible Reviews | Distinct orders with a retained 1–3 star review and text | Eligibility is measured after review deduplication. |
| AI Classified Reviews | Distinct orders assigned one of the seven complaint labels | Filters can isolate a cause or attribute results to a model. |
| AI Coverage % | AI Classified Reviews divided by AI Eligible Reviews | A separate ratio measures the fraction of all 1–3 star reviews that have text. |
| GMV Impacted | GMV attached to AI-classified orders | Serves as a prioritization signal for reviewing complaint categories. |

## Testable What-if assumptions

1. Multiply late orders by the chosen reduction rate to estimate orders moved into the on-time group.
2. Multiply those orders by the observed low-rating-rate gap between late deliveries and on-time deliveries to estimate avoided low ratings.
3. Multiply avoided low ratings by average order value to estimate protected GMV. Multiply protected GMV by the chosen take rate to estimate platform revenue.

The default inputs are a 20% late-order reduction and a 12% take rate. Fixed-decimal parameters retain all 11 reduction choices and all 13 take-rate choices. These are historical scenarios for prioritizing a pilot. Confirm impact by measuring an intervention against a comparable control. [What-if QA and expected outputs](../qa_and_validation/pre_release_qa_checklist.md)

The January 2017 GMV benchmark uses its observed value. Later months use the preceding complete month's GMV. GMV variance is shown for marketplace-level totals in the selected dates. The delivery and review thresholds are illustrative marketplace-wide targets. [Dashboard reconciliation](../qa_and_validation/reconciliation_report.md)
