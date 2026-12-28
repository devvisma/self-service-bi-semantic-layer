# Data quality & reconciliation report

## Data quality
- PASS: no duplicate order ids
- PASS: no nulls in key columns
- PASS: positive revenue
- PASS: returned flag is 0/1
- PASS: regions within governed list
- PASS: revenue = qty x price x (1 - discount)

## Metric reconciliation (governed catalogue)
- PASS: revenue by region sums to total
- PASS: orders by region sums to total
- PASS: revenue by channel sums to total
- PASS: orders by channel sums to total
- PASS: revenue by category sums to total
- PASS: orders by category sums to total
- PASS: revenue by month sums to total
- PASS: orders by month sums to total
- PASS: AOV x orders = revenue
- PASS: catalogue revenue = raw-table total
- PASS: catalogue return_rate = raw-table rate
- PASS: RLS: south_manager sees only South
- PASS: RLS: south_manager revenue = admin's South slice
- PASS: repeat_customer_rate within [0, 1]
