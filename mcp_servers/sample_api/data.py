CUSTOMERS = [
    {"id": f"c{i}", "name": n, "country": c}
    for i, (n, c) in enumerate([("Ada Lovelace", "GB"), ("Grace Hopper", "US"), ("Linus T", "US"),
                                ("Edsger D", "NL"), ("Alan Turing", "GB"), ("Margaret H", "US")], 1)
]
ORDERS = [
    {"id": f"o{i}", "customer_id": f"c{(i % 6) + 1}", "total": round(10.0 * i, 2),
     "status": "paid" if i % 3 else "pending"}
    for i in range(1, 13)
]
