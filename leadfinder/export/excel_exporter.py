from __future__ import annotations

from pathlib import Path

import pandas as pd


def export_leads_to_excel(df: pd.DataFrame, output_path: str) -> None:
    """
    Export leads DataFrame to an Excel file with basic formatting.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Leads")
        worksheet = writer.sheets["Leads"]

        for i, column_cells in enumerate(worksheet.columns, start=1):
            max_length = 0
            col = column_cells[0].column_letter
            for cell in column_cells:
                try:
                    cell_length = len(str(cell.value)) if cell.value is not None else 0
                    if cell_length > max_length:
                        max_length = cell_length
                except Exception:
                    continue
            adjusted_width = min(max_length + 2, 60)
            worksheet.column_dimensions[col].width = adjusted_width

