import csv
import re
from pathlib import Path


def validate_private_sector_csv(file_path):
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing source: {path}")

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))

    if len(rows) < 4 or not rows[0]:
        raise ValueError(f"{path.name}: missing headers or data")
    width = len(rows[0])
    for line, row in enumerate(rows, start=1):
        if len(row) != width:
            raise ValueError(f"{path.name}, line {line}: expected {width} columns, got {len(row)}")

    headers = list(zip(*rows[:3]))
    gender_cols = [i for i, h in enumerate(headers) if h == ("Gender",) * 3]
    category_cols = [i for i, h in enumerate(headers) if h == ("Category",) * 3]
    if not gender_cols or not category_cols:
        raise ValueError(f"{path.name}: missing Gender or Category columns")

    groups = {}
    for i, (kind, group, part) in enumerate(headers):
        if kind in ("Gender", "Category"):
            if (kind, group, part) != (kind, kind, kind):
                raise ValueError(f"{path.name}: invalid {kind} header in column {i + 1}")
            continue
        if kind != "Region" or not group.strip():
            raise ValueError(f"{path.name}: unknown header in column {i + 1}")
        groups.setdefault(group, {})
        if part in groups[group]:
            raise ValueError(f"{path.name}: duplicate {group}/{part} header")
        groups[group][part] = i

    if "Total" not in groups or len(groups) < 2:
        raise ValueError(f"{path.name}: missing national totals or regions")
    for group, positions in groups.items():
        expected = {"Saudi", "Non-Saudi", "Total"} if group == "Total" else {"S", "NS", "Total"}
        if set(positions) != expected:
            raise ValueError(f"{path.name}: incomplete columns for {group}")

    def count(text, line, column):
        if not re.fullmatch(r"(?:0|[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+)", text):
            raise ValueError(f"{path.name}, line {line}, column {column}: invalid count {text!r}")
        number = int(text.replace(",", ""))
        if number > 9223372036854775807:
            raise ValueError(f"{path.name}, line {line}, column {column}: count exceeds BIGINT")
        return number

    records = {}
    for line, row in enumerate(rows[3:], start=4):
        if len({row[i] for i in gender_cols}) != 1:
            raise ValueError(f"{path.name}, line {line}: conflicting Gender columns")
        if len({row[i] for i in category_cols}) != 1:
            raise ValueError(f"{path.name}, line {line}: conflicting Category columns")
        gender = row[gender_cols[0]]
        category = row[category_cols[0]].strip()
        if gender not in {"Male", "Female", "Total"} or not category:
            raise ValueError(f"{path.name}, line {line}: invalid gender/category")
        key = (category, gender)
        if key in records:
            raise ValueError(f"{path.name}, line {line}: duplicate category/gender")

        values = {}
        for group, positions in groups.items():
            values[group] = {part: count(row[i], line, i + 1) for part, i in positions.items()}
            left, right = ("Saudi", "Non-Saudi") if group == "Total" else ("S", "NS")
            if values[group][left] + values[group][right] != values[group]["Total"]:
                raise ValueError(f"{path.name}, line {line}: nationality sum mismatch in {group}")

        for regional_part, national_part in (("S", "Saudi"), ("NS", "Non-Saudi"), ("Total", "Total")):
            regional_sum = sum(v[regional_part] for name, v in values.items() if name != "Total")
            if regional_sum != values["Total"][national_part]:
                raise ValueError(f"{path.name}, line {line}: regional sum mismatch for {national_part}")
        records[key] = values

    categories = {cat for cat, _ in records}
    for category in categories:
        if any((category, gender) not in records for gender in ("Male", "Female", "Total")):
            raise ValueError(f"{path.name}: missing gender row for {category}")
        for group in groups:
            for part in groups[group]:
                if (records[(category, "Male")][group][part]
                        + records[(category, "Female")][group][part]
                        != records[(category, "Total")][group][part]):
                    raise ValueError(f"{path.name}: gender sum mismatch for {category}/{group}/{part}")

    return {"records": len(records), "regions": len(groups) - 1, "categories": len(categories)}


if __name__ == '__main__':
    project_root = Path(__file__).resolve().parents[2]
    source = project_root / 'data' / 'raw' / 'Health Manpower in the Private Sector.csv'
    print(validate_private_sector_csv(source))
