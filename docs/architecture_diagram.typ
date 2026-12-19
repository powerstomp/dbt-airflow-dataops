#import "@preview/fletcher:0.6.0" as fletcher: diagram, node, edge

#let architecture-diagram(show-title: true) = {
  set text(font: "Segoe UI", size: 9.5pt, fill: rgb("#0f172a"))
  show raw: set text(font: "Consolas", size: 7.2pt)

  let arch-card(title, body, accent, bg) = block(
    width: 162pt,
    inset: 9pt,
    radius: 6pt,
    fill: bg,
    stroke: 1.2pt + accent,
    [
      #text(weight: "bold", size: 10pt, fill: rgb("#0f172a"))[#title]
      #v(3pt)
      #text(size: 8.1pt, fill: rgb("#334155"))[#body]
    ],
  )

  align(center)[
    #if show-title [
      #text(weight: "bold", size: 13pt, fill: rgb("#0f172a"))[AdventureWorks DataOps Pipeline — System Architecture]
      #v(10pt)
    ]
    #diagram(
      spacing: (58pt, 46pt),
      node-inset: 0pt,
      edge-stroke: 1.2pt + rgb("#475569"),

      // Top row: Medallion Data Flow
      node((0, 0), arch-card(
        "SQL Server 2019 (:1433)",
        [AdventureWorks2014 OLTP \ `Sales`, `Person`, `Production` \ 6 source tables],
        rgb("#2563eb"),
        rgb("#eff6ff"),
      )),
      node((1, 0), arch-card(
        "Bronze Layer (6 Views)",
        [`brnz_customers`, `brnz_persons` \ `brnz_products`, `brnz_product_subcategories` \ `brnz_sales_order_headers` / `_details`],
        rgb("#d97706"),
        rgb("#fffbeb"),
      )),
      node((2, 0), arch-card(
        "Silver Layer (3 Tables)",
        [`slvr_customers` \ `slvr_products` \ `slvr_sales_orders` (+ indexes)],
        rgb("#64748b"),
        rgb("#f8fafc"),
      )),
      node((3, 0), arch-card(
        "Gold Layer (3 Marts)",
        [`gld_customer_metrics` \ `gld_product_performance` \ `gld_sales_summary` (+ indexes)],
        rgb("#ca8a04"),
        rgb("#fefce8"),
      )),

      // Bottom row: CI/CD, Airflow, Postgres, Consumers
      node((0, 1), arch-card(
        "GitHub Actions CI/CD",
        [`ci.yml`: lint, pytest, compile, test \ `deploy.yml`: `scripts/deploy.py`, \ backup, smoke gate, rollback],
        rgb("#7c3aed"),
        rgb("#f5f3ff"),
      )),
      node((1, 1), arch-card(
        "Apache Airflow (:8080)",
        [`dbt_transform` DAG (`@daily`) \ Quality gates + `retries=2` \ Failure/success webhooks],
        rgb("#059669"),
        rgb("#ecfdf5"),
      )),
      node((2, 1), arch-card(
        "PostgreSQL 13 (:5432)",
        [Airflow Metadata DB \ DAG state & task logs \ Volume: `postgres_data`],
        rgb("#0d9488"),
        rgb("#f0fdfa"),
      )),
      node((3, 1), arch-card(
        "BI & Lineage UI (:8081)",
        [VS Code `mssql` (`dev`/`test`/`prod`) \ `dbt docs serve` (shared target) \ 19 post-deploy smoke checks],
        rgb("#475569"),
        rgb("#f1f5f9"),
      )),

      // Orthogonal edges (no crossing boxes or text)
      edge((0, 0), (1, 0), "->", label: text(size: 8.5pt)[1:1 raw], label-side: left, label-sep: 5pt),
      edge((1, 0), (2, 0), "->", label: text(size: 8.5pt)[test gate], label-side: left, label-sep: 5pt),
      edge((2, 0), (3, 0), "->", label: text(size: 8.5pt)[test gate], label-side: left, label-sep: 5pt),

      edge((0, 1), (0, 0), "->", label: text(size: 8.5pt)[CI/CD + smoke], label-side: left, label-sep: 5pt),
      edge((1, 1), (1, 0), "->", label: text(size: 8.5pt)[orchestrates], label-side: left, label-sep: 5pt),
      edge((1, 1), (2, 1), "<->", label: text(size: 8.5pt)[state], label-side: left, label-sep: 5pt),
      edge((3, 0), (3, 1), "->", label: text(size: 8.5pt)[serves], label-side: left, label-sep: 5pt),
    )
  ]
}

#set page(width: auto, height: auto, margin: 14pt, fill: white)
#architecture-diagram(show-title: true)
