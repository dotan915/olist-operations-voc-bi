"""Build the Olist PBIP report and optionally refresh its local marts snapshot."""

import argparse
from contextlib import closing
import json
import os
from uuid import NAMESPACE_URL, uuid5

from dotenv import load_dotenv
import psycopg2

from semantic_model import FOLDER, export_marts, metadata

REPORT = FOLDER / "olist_ops_voc_bi.Report"
MODEL = FOLDER / "Olist.SemanticModel"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
DEFINITION = "item/report/definition"
NAVY, MUTED, RED, LIGHT, WHITE = "#1E3A5F", "#52647B", "#DC2626", "#F8FAFC", "#FFFFFF"
WIDTH, HEIGHT = 1440, 910


def save(path, schema, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"$schema": f"{SCHEMA}/{schema}/schema.json", **content} if schema else content
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def uid(name):
    return uuid5(NAMESPACE_URL, f"olist-report/{name}").hex[:20]


def field(table, name):
    return {"Measure" if table == "_Measures" else "Column": {
        "Expression": {"SourceRef": {"Entity": table}}, "Property": name,
    }}


def measure(name, label=None):
    return "_Measures", name, label or name


def projection(item):
    table, name, label = item
    return {"field": field(table, name), "queryRef": f"{table}.{name}", "nativeQueryRef": label,
            "active": True}


def literal(value):
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{value}D"
    return "'" + value.replace("'", "''") + "'"


def value(value):
    return {"expr": {"Literal": {"Value": literal(value)}}}


def color(hex_value):
    return {"solid": {"color": value(hex_value)}}


def props(**values):
    return [{"properties": {key: val if isinstance(val, dict) else value(val) for key, val in values.items()}}]


def filter_on(filter_key, table, column, selected, *, exclude=False, comparison=None):
    kind = "Measure" if table == "_Measures" else "Column"
    source_field = {kind: {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}}
    target = {"Literal": {"Value": literal(selected)}}
    if comparison is None:
        condition = {"In": {"Expressions": [source_field], "Values": [[target]]}}
        if exclude:
            condition = {"Not": {"Expression": condition}}
    else:
        condition = {"Comparison": {"ComparisonKind": comparison, "Left": source_field, "Right": target}}
    return {
        "name": uid(filter_key), "field": field(table, column),
        "type": "Advanced" if comparison is not None else "Categorical",
        "filter": {"Version": 2, "From": [{"Name": "t", "Entity": table, "Type": 0}],
                   "Where": [{"Condition": condition}]},
        "isHiddenInViewMode": True, "isLockedInViewMode": True,
    }


class Page:
    def __init__(self, name, *, cross_filters=()):
        self.name = name
        self.key = uid(name)
        self.path = REPORT / "definition" / "pages" / self.key
        self.order = 0
        definition = {
            "name": self.key, "displayName": name, "displayOption": "FitToPage", "width": WIDTH, "height": HEIGHT,
            "objects": {"background": props(color=color(LIGHT), transparency=0)},
        }
        if cross_filters:
            definition["visualInteractions"] = [
                {"source": uid(f"{name}/{source}"), "target": uid(f"{name}/{target}"), "type": "DataFilter"}
                for source, target in cross_filters
            ]
        save(self.path / "page.json", f"{DEFINITION}/page/2.0.0", definition)

    def visual(self, key, visual_type, bounds, *, title=None, roles=None, objects=None, filters=None,
               sort=None, white=True, sync_group=None, title_measure=None):
        x, y, width, height = bounds
        name = uid(f"{self.name}/{key}")
        container = {
            "title": props(show=bool(title or title_measure), text={"expr": field("_Measures", title_measure)}
                           if title_measure else title or "", fontColor=color(NAVY), fontSize=13),
            "background": props(show=white, color=color(WHITE), transparency=0),
            "border": props(show=white, color=color("#E5ECF3"), radius=6),
        }
        visual = {"visualType": visual_type, "visualContainerObjects": container, "drillFilterOtherVisuals": True}
        if roles:
            visual["query"] = {"queryState": {role: {"projections": [projection(item) for item in items]}
                                              for role, items in roles.items()}}
        if sort:
            table, column, direction = sort
            visual["query"]["sortDefinition"] = {"sort": [{"field": field(table, column), "direction": direction}]}
        if objects:
            visual["objects"] = objects
        if sync_group:
            visual["syncGroup"] = {"groupName": sync_group, "fieldChanges": True, "filterChanges": True}
        payload = {"name": name, "position": {
            "x": x, "y": y, "width": width, "height": height, "z": self.order * 1000, "tabOrder": self.order * 1000,
        }, "visual": visual}
        if filters:
            payload["filterConfig"] = {"filters": filters}
        save(self.path / "visuals" / name / "visual.json", f"{DEFINITION}/visualContainer/2.7.0", payload)
        self.order += 1

    def text(self, key, text, bounds, *, size=12, ink=MUTED):
        self.visual(key, "textbox", bounds, white=False, objects={"general": [{"properties": {
            "paragraphs": [{"textRuns": [{"value": text, "textStyle": {
                "fontFamily": "Segoe UI Semibold" if size >= 20 else "Segoe UI",
                "fontSize": f"{size}pt", "color": ink,
            }}]}],
        }}]})

    def card(self, key, metric, bounds, *, title=None, size=25, ink=None, conditional=None, white=True):
        label_color = color(ink or NAVY)
        if conditional:
            label_color = {"solid": {"color": {"expr": field("_Measures", conditional)}}}
        self.visual(key, "card", bounds, title=title, white=white,
                    roles={"Values": [measure(metric)]}, objects={
                        "labels": props(color=label_color, fontSize=size, labelDisplayUnits=1),
                        "categoryLabels": props(show=False),
                    })

    def slicer(self, key, item, bounds, *, title=None, selected=None, sync_group=None):
        config = {}
        if selected is not None:
            config = filter_on(key, *item[:2], selected)["filter"]
        objects = {"data": props(mode="Dropdown"), "selection": props(singleSelect=selected is not None),
                   "header": props(show=False)}
        if config:
            objects["general"] = props(filter={"filter": config})
        self.visual(key, "slicer", bounds, title=title, roles={"Values": [item]}, objects=objects, sync_group=sync_group)

    def heading(self):
        self.text("heading", self.name, (24, 12, 1100, 62), size=23, ink=NAVY)
        for idx, (table, column, title) in enumerate([
            ("dim_date", "year_month", "Order month"), ("dim_customer", "customer_region", "Customer region"),
            ("dim_customer", "customer_state", "Customer state"), ("dim_product", "category_name_en", "Category"),
        ]):
            self.slicer(column, (table, column, title), (24 + idx * 352, 76, 336, 68), title=title, sync_group=column)


def overview():
    page = Page("Executive Overview")
    page.heading()
    for idx, (metric, title, reference) in enumerate([
        ("GMV", "GMV", "GMV vs Target Label"), ("Delivered Orders", "Delivered orders", "Delivered MoM Label"),
        ("On-Time Delivery %", "On-time delivery", "SLA Target Label"), ("Avg Review Score", "Avg. review score", "Rating Target Label"),
        ("GMV at Risk (1-2★)", "GMV at risk (1–2★)", "Risk MoM Label"),
    ]):
        x = 24 + idx * 281
        page.card(metric, metric, (x, 152, 268, 105), title=title,
                  conditional="SLA Status Color" if metric == "On-Time Delivery %" else None)
        page.card(reference, reference, (x + 10, 229, 248, 25), size=10, ink=MUTED, white=False)
    page.visual("sales trend", "lineClusteredColumnComboChart", (24, 275, 801, 346), title_measure="Sales Trend Title",
                roles={"Category": [("dim_date", "year_month", "Order month")], "Y": [measure("GMV")],
                       "Y2": [measure("On-Time Delivery %"), measure("Target On-Time Rate")]},
                sort=("dim_date", "year_month", "Ascending"), objects={"legend": props(show=True, position="Top")})
    page.visual("top categories", "clusteredBarChart", (841, 275, 575, 346), title="Top 8 categories by GMV",
                roles={"Category": [("dim_product", "category_name_en", "Category")], "Y": [measure("GMV")],
                       "Tooltips": [measure("Low Rating Rate %")]}, sort=("_Measures", "GMV", "Descending"),
                filters=[filter_on("top gmv", "_Measures", "Category GMV Rank", 8, comparison=4)],
                objects={"dataPoint": [{"properties": {"fill": {"solid": {"color": {
                    "expr": field("_Measures", "Category Risk Color")}}}}, "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}]})
    page.visual("region state summary", "pivotTable", (24, 637, 726, 249), title="Delivery and sales by region",
                roles={"Rows": [("dim_customer", "customer_region", "Region")],
                       "Values": [measure(m) for m in ("GMV", "Total Orders", "On-Time Delivery %", "Low Rating Rate %", "GMV at Risk (1-2★)")]})
    page.visual("state summary", "tableEx", (766, 637, 650, 249), title="States ranked by GMV",
                roles={"Values": [("dim_customer", "customer_state", "State"),
                                  *[measure(m) for m in ("GMV", "Total Orders", "Late Delivery %", "Low Rating Rate %")]]},
                sort=("_Measures", "GMV", "Descending"))
    return page


def operations():
    page = Page("Operations, Seller SLA & What-If")
    page.heading()
    page.visual("delivery stages", "clusteredBarChart", (24, 152, 622, 295), title="Average days by delivery stage",
                roles={"Category": [("Delivery Stage", "Stage", "Stage")], "Y": [measure("Stage Days", "Days")]},
                sort=("Delivery Stage", "Stage", "Ascending"))
    page.visual("delivery rating", "clusteredColumnChart", (662, 152, 754, 295), title="Review score by delivery delay",
                roles={"Category": [("fact_orders", "delay_bucket", "Delay bucket")], "Y": [measure("Avg Review Score")],
                       "Tooltips": [measure("Rated Orders"), measure("Avg Delay Days (Late)")]}, sort=("fact_orders", "delay_bucket", "Ascending"))
    page.visual("seller scatter", "scatterChart", (24, 463, 737, 423), title="Seller dispatch performance | 20+ orders",
                roles={"Category": [("dim_seller", "seller_id", "Seller")], "X": [measure("Seller Order Volume", "Orders")],
                       "Y": [measure("Seller Late Dispatch %", "Late dispatch")], "Size": [measure("Seller GMV", "GMV")]},
                filters=[filter_on("seller minimum", "_Measures", "Seller Order Volume", 20, comparison=2)])
    page.text("simulator heading", "Delivery improvement simulator", (785, 460, 610, 50), size=17, ink=NAVY)
    page.slicer("late reduction", ("Late Reduction %", "Percent", "Late orders converted to on-time"), (785, 513, 306, 68),
                title="Late orders converted to on-time", selected=0.2)
    page.slicer("take rate", ("Assumed Take-Rate %", "Percent", "Assumed marketplace take rate"), (1107, 513, 309, 68),
                title="Assumed marketplace take rate", selected=0.12)
    for idx, (metric, title) in enumerate([
        ("Prevented Low-Rating Orders", "Low ratings avoided"), ("Protected GMV (At-Risk Avoided)", "Protected GMV"),
        ("Protected Marketplace Revenue (Est.)", "Est. platform revenue"),
    ]):
        page.card(metric, metric, (785 + idx * 213, 601, 205, 122), title=title, size=19)
    page.text("assumptions", "Scenario uses the observed late vs on-time rating gap and the selected take rate. It assumes order mix and average order value remain constant.",
              (785, 748, 622, 106), size=13)
    return page


def voice_of_customer():
    page = Page("AI Voice of Customer & Root Cause", cross_filters=(
        ("cause distribution", "review detail"),
        ("category root matrix", "review detail"),
    ))
    page.heading()
    for idx, (metric, title) in enumerate([
        ("AI Classified Reviews", "Classified reviews"), ("AI Eligible Reviews", "Eligible reviews"),
        ("AI Coverage %", "AI coverage"), ("GMV Impacted", "GMV on classified orders"),
    ]):
        page.card(metric, metric, (24 + idx * 352, 152, 336, 99), title=title)
    root = ("dim_issue_root_cause", "Cause", "Root cause")
    classified = filter_on("classified only", "dim_issue_root_cause", "root_cause_key", "not_classified", exclude=True)
    page.visual("cause distribution", "clusteredBarChart", (24, 267, 532, 315), title="Classified reviews by root cause",
                roles={"Category": [root], "Y": [measure("AI Classified Reviews", "Reviews")],
                       "Tooltips": [measure("GMV Impacted")]}, filters=[classified], sort=("_Measures", "AI Classified Reviews", "Descending"))
    fill_rule = {"solid": {"color": {"expr": {"FillRule": {
        "Input": field("_Measures", "AI Classified Reviews"), "FillRule": {"linearGradient2": {
            "min": {"color": {"Literal": {"Value": "'#F1F5F9'"}}}, "max": {"color": {"Literal": {"Value": "'#9FBDDC'"}}},
        }},
    }}}}}
    page.visual("category root matrix", "pivotTable", (572, 267, 844, 315), title="Top 10 categories × root cause",
                roles={"Rows": [("dim_product", "category_name_en", "Category")], "Columns": [root],
                       "Values": [measure("AI Classified Reviews", "Reviews")]},
                filters=[classified, filter_on("top categories voc", "_Measures", "Category VoC Rank", 10, comparison=4)],
                objects={"values": [{"properties": {"backColor": fill_rule}, "selector": {
                    "data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": "_Measures.AI Classified Reviews",
                }}]})
    page.visual("review detail", "tableEx", (24, 598, 1392, 288), title="Review details | select a cause or category above",
                roles={"Values": [("fact_orders", "order_id", "Order ID"), ("fact_orders", "review_score", "Rating"),
                                  ("fact_orders", "delay_days", "Delay (days)"), ("dim_issue_root_cause", "root_cause_label", "Root cause"),
                                  ("fact_orders", "ai_short_summary", "AI summary"),
                                  ("fact_orders", "review_comment_message", "Original review (Portuguese)")]},
                filters=[classified, filter_on("visible review", "_Measures", "Visible Review", 1, comparison=0)],
                objects={"values": props(wordWrap=True),
                         "columnWidth": [{"selector": {"metadata": ref}, "properties": {"value": value(width)}}
                                         for ref, width in (("fact_orders.order_id", 232), ("fact_orders.review_score", 90),
                                                            ("fact_orders.delay_days", 74), ("dim_issue_root_cause.root_cause_label", 190),
                                                            ("fact_orders.ai_short_summary", 265), ("fact_orders.review_comment_message", 503))]})
    return page


def build(server, database):
    save(FOLDER / "olist_ops_voc_bi.pbip", "pbip/pbipProperties/1.0.0", {
        "version": "1.0", "artifacts": [{"report": {"path": REPORT.name}}], "settings": {"enableAutoRecovery": True},
    })
    save(MODEL / "definition.pbism", "item/semanticModel/definitionProperties/1.0.0", {"version": "1.0", "settings": {}})
    save(MODEL / "model.bim", None, metadata(server, database))
    save(REPORT / "definition.pbir", "item/report/definitionProperties/2.0.0", {
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{MODEL.name}"}},
    })
    save(REPORT / "definition" / "version.json", f"{DEFINITION}/versionMetadata/1.0.0", {"version": "2.0.0"})
    pages = [overview(), operations(), voice_of_customer()]
    save(REPORT / "definition" / "pages" / "pages.json", f"{DEFINITION}/pagesMetadata/1.0.0", {
        "pageOrder": [page.key for page in pages], "activePageName": pages[0].key,
    })
    theme_version = {"visual": "1.8.100", "report": "2.0.100", "page": "1.3.100"}
    save(REPORT / "definition" / "report.json", f"{DEFINITION}/report/3.0.0", {
        "themeCollection": {"customTheme": {"name": "Olist.json", "reportVersionAtImport": theme_version, "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources", "items": [
            {"name": "Olist.json", "path": "Olist.json", "type": "CustomTheme"},
        ]}],
        "filterConfig": {"filters": [filter_on("complete analysis window", "dim_date", "is_complete_analysis_window", True)]},
        "objects": {"outspacePane": props(visible=False, expanded=False)},
        "settings": {"defaultFilterActionIsDataFilter": True, "defaultDrillFilterOtherVisuals": True},
    })
    save(REPORT / "StaticResources" / "RegisteredResources" / "Olist.json", None, {
        "name": "Olist", "dataColors": [NAVY, "#4A6D97", "#16A34A", "#7190B3", RED, "#A5B6CA"],
        "background": LIGHT, "foreground": NAVY, "tableAccent": NAVY, "bad": RED, "good": "#16A34A",
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-snapshot", action="store_true", help="Export current PostgreSQL marts for a local Power BI refresh.")
    parser.add_argument("--snapshot-only", action="store_true", help="Export data without rewriting the editable report definition.")
    args = parser.parse_args()
    load_dotenv(FOLDER.parent / ".env", encoding="utf-8-sig")
    host, port, database = os.getenv("PG_HOST", "127.0.0.1"), os.getenv("PG_PORT", "55432"), os.getenv("PG_DB", "olist_bi")
    if args.refresh_snapshot or args.snapshot_only:
        with closing(psycopg2.connect(host=host, port=port, dbname=database, user=os.environ["PG_USER"],
                                      password=os.environ["PG_PASSWORD"], connect_timeout=10)) as con:
            export_marts(con)
    if not args.snapshot_only:
        build(f"{host}:{port}", database)


if __name__ == "__main__":
    main()
