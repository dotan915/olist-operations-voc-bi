"""Import model for the Olist Power BI project."""

from pathlib import Path
from textwrap import dedent

from psycopg2 import sql

FOLDER = Path(__file__).resolve().parent
SNAPSHOT = FOLDER / "snapshot"
MARTS = {
    "dim_date": {
        "date_key": "int64", "full_date": "dateTime", "year_month": "string",
        "is_complete_analysis_window": "boolean",
    },
    "dim_customer": {
        "customer_unique_id": "string", "customer_region": "string", "customer_state": "string",
    },
    "dim_product": {"product_id": "string", "category_name_en": "string"},
    "dim_seller": {"seller_id": "string", "seller_state": "string", "seller_region": "string"},
    "dim_issue_root_cause": {
        "root_cause_key": "string", "root_cause_label": "string", "owner_department": "string",
    },
    "fact_monthly_targets": {
        "target_date_key": "int64", "target_gmv": "decimal", "target_on_time_rate": "double",
        "target_avg_rating": "double",
    },
    "fact_orders": {
        "order_id": "string", "customer_unique_id": "string", "order_purchase_date_key": "int64",
        "root_cause_key": "string", "order_status": "string", "total_item_value": "decimal",
        "total_freight_value": "decimal", "approval_hours": "double", "seller_handover_days": "double",
        "carrier_transit_days": "double", "delay_days": "int64", "delay_bucket": "string",
        "is_late_delivery": "boolean", "review_score": "int64", "has_review_comment": "boolean",
        "is_low_rating": "boolean", "review_comment_message": "string", "ai_short_summary": "string",
        "ai_response_model": "string", "ai_severity_score": "int64", "ai_sentiment": "string",
    },
    "fact_order_items": {
        "order_item_sk": "string", "order_id": "string", "order_purchase_date_key": "int64",
        "customer_unique_id": "string", "product_id": "string", "seller_id": "string",
        "price": "decimal", "freight_value": "decimal", "is_seller_late_dispatch": "boolean",
    },
}
M_TYPES = {
    "int64": "Int64.Type", "dateTime": "type date", "boolean": "type logical",
    "string": "type text", "decimal": "Currency.Type", "double": "type number",
}
SLICED_ORDERS = "KEEPFILTERS(TREATAS(VALUES(fact_order_items[order_id]), fact_orders[order_id]))"
ITEM_SCOPE = "ISFILTERED(dim_product) || ISFILTERED(dim_seller)"
ORDERS_ON_ITEMS = "KEEPFILTERS(TREATAS(VALUES(fact_orders[order_id]), fact_order_items[order_id]))"


def order_scope(expression):
    return f"IF({ITEM_SCOPE}, CALCULATE({expression}, {SLICED_ORDERS}), {expression})"


def month_over_month(metric):
    return dedent(f'''\
        VAR LatestMonth = MAX(dim_date[year_month])
        VAR CurrentValue = CALCULATE([{metric}], REMOVEFILTERS(dim_date), dim_date[year_month] = LatestMonth)
        VAR PriorDates = CALCULATETABLE(DATEADD(dim_date[full_date], -1, MONTH), REMOVEFILTERS(dim_date), dim_date[year_month] = LatestMonth)
        VAR PriorValue = CALCULATE([{metric}], REMOVEFILTERS(dim_date), PriorDates)
        RETURN DIVIDE(CurrentValue - PriorValue, PriorValue, 0)''')


def export_marts(connection):
    """Export a consistent local snapshot from the same dbt marts used by PostgreSQL mode."""
    SNAPSHOT.mkdir(exist_ok=True)
    with connection.cursor() as cursor:
        cursor.execute("set transaction isolation level repeatable read read only")
        for table, columns in MARTS.items():
            query = sql.SQL("COPY (SELECT {} FROM marts.{} ORDER BY {}) TO STDOUT WITH CSV HEADER NULL ''")
            query = query.format(sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table),
                                 sql.Identifier(next(iter(columns))))
            temp = SNAPSHOT / f"{table}.tmp"
            with temp.open("w", encoding="utf-8", newline="") as stream:
                cursor.copy_expert(query.as_string(cursor), stream)
            temp.replace(SNAPSHOT / f"{table}.csv")
            print(f"Exported {table}")


def partition(name, expression):
    return {"name": name, "mode": "import", "source": {"type": "m", "expression": expression}}


def input_table(name, columns):
    column_list = ", ".join(f'"{key}"' for key in columns)
    types = ", ".join(f'{{"{key}", {M_TYPES[value]}}}' for key, value in columns.items())
    result_step = {"fact_orders": "Ranked", "dim_issue_root_cause": "Labeled"}.get(name, "Typed")
    expression = dedent(f'''\
        let
            Source = if OlistSourceMode = "PostgreSQL" then
                PostgreSQL.Database(OlistPostgreSQLServer, OlistDatabase){{[Schema="marts",Item="{name}"]}}[Data]
            else
                Table.PromoteHeaders(Csv.Document(File.Contents(OlistSnapshotDirectory & "\\{name}.csv"),
                    [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true]),
            Columns = Table.SelectColumns(Source, {{{column_list}}}),
            Booleans = Table.TransformColumns(Columns, {{{', '.join(f'{{"{key}", each if _ = "t" then true else if _ = "f" then false else _, type any}}' for key, value in columns.items() if value == 'boolean')}}}),
            Typed = Table.TransformColumnTypes(Booleans, {{{types}}}, "en-US")
        in
            {result_step}''').splitlines()
    if name == "fact_orders":
        expression[-3] += ','
        expression.insert(-2, '    Ranked = Table.AddColumn(Typed, "delay_bucket_rank", each '
                          'List.PositionOf({"On-Time", "1-3 Days Late", "4-7 Days Late", "8-14 Days Late", '
                          '">14 Days Late", "Not Delivered"}, [delay_bucket]), Int64.Type)')
    if name == "dim_issue_root_cause":
        expression[-3] += ','
        expression.insert(-2, '    Labeled = Table.AddColumn(Typed, "Cause", each Record.FieldOrDefault(['
                          'delivery_delay="Delivery delay", wrong_or_missing_item="Wrong/missing", '
                          'damaged_or_packaging="Damage/packaging", product_quality_mismatch="Quality mismatch", '
                          'cancellation_or_refund="Cancel/refund", seller_or_cs_issue="Seller/support", '
                          'other_or_generic_negative="Other negative"], [root_cause_key], [root_cause_label]), type text)')
    result = {"name": name, "columns": [], "partitions": [partition(name, expression)]}
    for column, kind in columns.items():
        definition = {"name": column, "sourceColumn": column, "dataType": kind, "summarizeBy": "none"}
        if column.endswith("_key") and column != "root_cause_key":
            definition["isHidden"] = True
        if column == "full_date":
            definition.update(isKey=True, formatString="yyyy-MM-dd")
        if column == "delay_bucket":
            definition["sortByColumn"] = "delay_bucket_rank"
        result["columns"].append(definition)
    if name == "dim_date":
        result["dataCategory"] = "Time"
    if name == "fact_orders":
        result["columns"].append({
            "name": "delay_bucket_rank", "sourceColumn": "delay_bucket_rank", "dataType": "int64", "isHidden": True,
        })
    if name == "dim_issue_root_cause":
        result["columns"].append({"name": "Cause", "sourceColumn": "Cause", "dataType": "string", "summarizeBy": "none"})
    return result


def parameter_table(name, first, last, step):
    # Fixed decimals keep every percentage step and endpoint selectable by exact value.
    series = f"GENERATESERIES(CURRENCY({first} / 100), CURRENCY({last} / 100), CURRENCY({step} / 100))"
    return {
        "name": name,
        "columns": [{"type": "calculatedTableColumn", "name": "Percent", "dataType": "decimal",
                     "sourceColumn": "[Value]", "formatString": "0%", "summarizeBy": "none"}],
        "partitions": [{"name": name, "mode": "import", "source": {
            "type": "calculated", "expression": series}}],
        "annotations": [{"name": "PBI_IsParameterTable", "value": "1"}],
    }


def measures():
    currency, percent, integer = '"R$ "#,0.00', "0.0%", "#,0"
    sales = [
        ("GMV", f"COALESCE(IF({ITEM_SCOPE}, CALCULATE(SUM(fact_order_items[price]), {ORDERS_ON_ITEMS}), SUM(fact_orders[total_item_value])), 0)", currency),
        ("Total Freight", f"COALESCE(IF({ITEM_SCOPE}, CALCULATE(SUM(fact_order_items[freight_value]), {ORDERS_ON_ITEMS}), SUM(fact_orders[total_freight_value])), 0)", currency),
        ("Total Orders", f"COALESCE({order_scope('DISTINCTCOUNT(fact_orders[order_id])')}, 0)", integer),
        ("Delivered Orders", 'CALCULATE([Total Orders], KEEPFILTERS(fact_orders[order_status] = "delivered"))', integer),
        ("AOV", "DIVIDE([GMV], [Total Orders], 0)", currency),
        ("GMV MoM %", month_over_month("GMV"), percent),
        ("Target GMV", "SUM(fact_monthly_targets[target_gmv])", currency),
        ("GMV vs Target %", f"IF(ISFILTERED(dim_customer) || {ITEM_SCOPE} || "
                             "ISFILTERED(dim_issue_root_cause) || ISFILTERED(fact_orders), BLANK(), "
                             "DIVIDE([GMV] - [Target GMV], [Target GMV]))", percent),
        ("Delivered Orders MoM %", month_over_month("Delivered Orders"), percent),
    ]
    operations = [
        ("Late Orders", "CALCULATE([Delivered Orders], KEEPFILTERS(fact_orders[is_late_delivery] = TRUE()))", integer),
        ("On-Time Delivery %", "DIVIDE([Delivered Orders] - [Late Orders], [Delivered Orders], 0)", percent),
        ("Late Delivery %", "DIVIDE([Late Orders], [Delivered Orders], 0)", percent),
        ("Avg Delay Days (Late)", "CALCULATE(" + order_scope("AVERAGE(fact_orders[delay_days])") + ", fact_orders[is_late_delivery] = TRUE())", "0.0"),
        ("Seller Late Dispatch %", "DIVIDE(CALCULATE(COUNTROWS(fact_order_items), fact_order_items[is_seller_late_dispatch] = TRUE()), COUNTROWS(fact_order_items), 0)", percent),
        ("Freight Ratio %", "DIVIDE([Total Freight], [GMV], 0)", percent),
        ("Target On-Time Rate", "AVERAGE(fact_monthly_targets[target_on_time_rate])", percent),
        ("Avg Approval Days", "DIVIDE(" + order_scope("AVERAGE(fact_orders[approval_hours])") + ", 24, 0)", "0.0"),
        ("Avg Seller Handover Days", order_scope("AVERAGE(fact_orders[seller_handover_days])"), "0.0"),
        ("Avg Carrier Transit Days", order_scope("AVERAGE(fact_orders[carrier_transit_days])"), "0.0"),
        ("Stage Days", 'SWITCH(SELECTEDVALUE(\'Delivery Stage\'[Stage]), "Approval", [Avg Approval Days], "Seller handover", [Avg Seller Handover Days], "Carrier transit", [Avg Carrier Transit Days])', "0.0"),
        ("Seller Order Volume", "COALESCE(DISTINCTCOUNT(fact_order_items[order_id]), 0)", integer),
        ("Seller GMV", "COALESCE(SUM(fact_order_items[price]), 0)", currency),
    ]
    cx = [
        ("Avg Review Score", order_scope("AVERAGE(fact_orders[review_score])"), "0.00"),
        ("Target Avg Rating", "AVERAGE(fact_monthly_targets[target_avg_rating])", "0.00"),
        ("Low Rating Orders (1-2★)", "CALCULATE([Total Orders], KEEPFILTERS(fact_orders[is_low_rating] = TRUE()))", integer),
        ("Rated Orders", "CALCULATE([Total Orders], KEEPFILTERS(NOT ISBLANK(fact_orders[review_score])))", integer),
        ("Low Rating Rate %", "DIVIDE([Low Rating Orders (1-2★)], [Rated Orders], 0)", percent),
        ("GMV at Risk (1-2★)", "CALCULATE([GMV], KEEPFILTERS(fact_orders[is_low_rating] = TRUE()))", currency),
        ("GMV at Risk MoM %", month_over_month("GMV at Risk (1-2★)"), percent),
        ("AI Eligible Reviews", "CALCULATE([Total Orders], KEEPFILTERS(fact_orders[has_review_comment] = TRUE()), KEEPFILTERS(fact_orders[review_score] IN {1, 2, 3}))", integer),
        ("AI Classified Reviews", 'CALCULATE([Total Orders], KEEPFILTERS(fact_orders[root_cause_key] <> "not_classified"))', integer),
        ("AI Coverage %", "DIVIDE([AI Classified Reviews], [AI Eligible Reviews], 0)", percent),
        ("GMV Impacted", 'CALCULATE([GMV], KEEPFILTERS(fact_orders[root_cause_key] <> "not_classified"))', currency),
        ("Low Rating Rate Late", "CALCULATE([Low Rating Rate %], fact_orders[is_late_delivery] = TRUE(), NOT ISBLANK(fact_orders[delay_days]))", percent),
        ("Low Rating Rate On-Time", 'CALCULATE([Low Rating Rate %], fact_orders[delay_bucket] = "On-Time")', percent),
        ("Visible Review", "IF([AI Classified Reviews] > 0, 1, BLANK())", integer),
        ("Category GMV Rank", "RANKX(ALLSELECTED(dim_product[category_name_en]), [GMV], , DESC, DENSE)", integer),
        ("Category VoC Rank", "RANKX(ALLSELECTED(dim_product[category_name_en]), CALCULATE([AI Classified Reviews], REMOVEFILTERS(dim_issue_root_cause)), , DESC, DENSE)", integer),
    ]
    simulator = [
        ("Late Reduction % Value", "SELECTEDVALUE('Late Reduction %'[Percent], 0.20)", percent),
        ("Assumed Take-Rate % Value", "SELECTEDVALUE('Assumed Take-Rate %'[Percent], 0.12)", percent),
        ("Prevented Low-Rating Orders", "[Late Orders] * [Late Reduction % Value] * ([Low Rating Rate Late] - [Low Rating Rate On-Time])", integer),
        ("Protected GMV (At-Risk Avoided)", "[Prevented Low-Rating Orders] * [AOV]", currency),
        ("Protected Marketplace Revenue (Est.)", "[Protected GMV (At-Risk Avoided)] * [Assumed Take-Rate % Value]", currency),
    ]
    presentation = [
        ("GMV vs Target Label", 'IF(ISBLANK([GMV vs Target %]), "Benchmark at marketplace level", '
                                'FORMAT([GMV vs Target %], "+0.0%;-0.0%;0.0%") & " vs target")', None),
        ("Delivered MoM Label", 'FORMAT([Delivered Orders MoM %], "+0.0%;-0.0%;0.0%") & " latest month MoM"', None),
        ("SLA Target Label", '"Target " & FORMAT([Target On-Time Rate], "0%")', None),
        ("Rating Target Label", '"Target " & FORMAT([Target Avg Rating], "0.00")', None),
        ("Risk MoM Label", 'FORMAT([GMV at Risk MoM %], "+0.0%;-0.0%;0.0%") & " latest month MoM"', None),
        ("SLA Status Color", 'IF([On-Time Delivery %] < [Target On-Time Rate], "#DC2626", "#16A34A")', None),
        ("Category Risk Color", 'IF([Low Rating Rate %] >= CALCULATE([Low Rating Rate %], ALLSELECTED(dim_product[category_name_en])), "#DC2626", "#1E3A5F")', None),
        ("Sales Trend Title", '"Monthly sales and delivery | " & MIN(dim_date[year_month]) & " to " & MAX(dim_date[year_month])', None),
    ]
    result = []
    for folder, group in (("01. Sales & Growth", sales), ("02. Operations & SLA", operations), ("03. CX & AI VoC", cx),
                          ("04. What-If Simulator", simulator), ("05. Presentation", presentation)):
        for name, expression, format_string in group:
            measure = {"name": name, "expression": expression.splitlines(), "displayFolder": folder}
            if format_string:
                measure["formatString"] = format_string
            result.append(measure)
    return result


def metadata(server, database):
    tables = [input_table(name, columns) for name, columns in MARTS.items()]
    tables.extend([
        parameter_table("Late Reduction %", 0, 50, 5),
        parameter_table("Assumed Take-Rate %", 8, 20, 1),
        {"name": "Delivery Stage", "columns": [
            {"name": "Stage", "dataType": "string", "sourceColumn": "Stage", "sortByColumn": "Sequence"},
            {"name": "Sequence", "dataType": "int64", "sourceColumn": "Sequence", "isHidden": True},
        ], "partitions": [partition("Delivery Stage", '#table(type table [Stage=text, Sequence=Int64.Type], {{"Approval",1},{"Seller handover",2},{"Carrier transit",3}})')]},
        {"name": "_Measures", "columns": [{"name": "Anchor", "dataType": "int64", "sourceColumn": "Anchor", "isHidden": True}],
         "partitions": [partition("_Measures", "#table(type table [Anchor=Int64.Type], {{0}})")], "measures": measures()},
    ])
    links = [
        ("fact_orders", "order_purchase_date_key", "dim_date", "date_key"),
        ("fact_orders", "customer_unique_id", "dim_customer", "customer_unique_id"),
        ("fact_orders", "root_cause_key", "dim_issue_root_cause", "root_cause_key"),
        ("fact_order_items", "order_purchase_date_key", "dim_date", "date_key"),
        ("fact_order_items", "customer_unique_id", "dim_customer", "customer_unique_id"),
        ("fact_order_items", "product_id", "dim_product", "product_id"),
        ("fact_order_items", "seller_id", "dim_seller", "seller_id"),
        ("fact_monthly_targets", "target_date_key", "dim_date", "date_key"),
    ]
    relationships = [dict(name=f"{source}_{target}", fromTable=source, fromColumn=foreign_key, toTable=target,
                          toColumn=primary_key, crossFilteringBehavior="oneDirection")
                     for source, foreign_key, target, primary_key in links]
    expressions = [dict(name=name, kind="m", expression=f'"{value}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]')
                   for name, value in (("OlistSourceMode", "Snapshot"), ("OlistPostgreSQLServer", server),
                                       ("OlistDatabase", database), ("OlistSnapshotDirectory", SNAPSHOT))]
    return {
        "name": "Olist Operations and VoC", "compatibilityLevel": 1600, "model": {
            "culture": "en-US", "sourceQueryCulture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "tables": tables, "relationships": relationships, "expressions": expressions,
            "annotations": [{"name": "__PBI_TimeIntelligenceEnabled", "value": "0"}],
        },
    }
