SAMPLE = {
    "partition_count": 8,
    "build_rows": 2,
    "deliveries": [
        {"delivery_id": "DLV-WALL-11", "hire_tag": "SET-WALL", "units": 4},
        {"delivery_id": "DLV-WALL-12", "hire_tag": "SET-WALL", "units": 2},
        {"delivery_id": "DLV-WALL-13", "hire_tag": "SET-WALL", "units": 6},
        {"delivery_id": "DLV-RAIL-4", "hire_tag": "SET-RAIL", "units": 2},
        {"delivery_id": "DLV-FLAT-1", "hire_tag": "SET-FLAT", "units": 4},
        {"delivery_id": "DLV-CASE-8", "hire_tag": "SET-CASE", "units": 1},
        {"delivery_id": "DLV-CURTAIN-9", "hire_tag": "SET-CURTAIN", "units": 4},
        {"delivery_id": "DLV-UNK-1", "hire_tag": None, "units": 2},
    ],
    "pickups": [
        {"pickup_id": "RET-WALL-21", "hire_tag": "SET-WALL", "units": 3, "condition": "ok"},
        {"pickup_id": "RET-WALL-22", "hire_tag": "SET-WALL", "units": 4, "condition": "ok"},
        {"pickup_id": "RET-WALL-23", "hire_tag": "SET-WALL", "units": 5, "condition": "ok"},
        {"pickup_id": "RET-RAIL-7", "hire_tag": "SET-RAIL", "units": 2, "condition": "ok"},
        {"pickup_id": "RET-FLAT-3", "hire_tag": "SET-FLAT", "units": 2, "condition": "ok"},
        {"pickup_id": "RET-CASE-7", "hire_tag": "SET-CASE", "units": 1, "condition": "repair"},
        {"pickup_id": "RET-ORPHAN-3", "hire_tag": "SET-CART", "units": 1, "condition": "ok"},
        {"pickup_id": "RET-UNK-9", "hire_tag": None, "units": 2, "condition": "discard"},
    ],
}
