"""Team-corrected default doc_type per pseudonymous dataset category (labels only; decided 4 Dec 2026).

Used before keyword rules; recorded as doc_type_rule='category_default'. A per-file private override can still
correct individual files (e.g. attachments inside the bulletin category). Descriptions: docs/NeonBerg_Data_Workflow.md §3.
"""
CATEGORY_DOC_TYPES = {
    "D01": "catalogue", "D02": "dop", "D03": "environmental", "D04": "eta", "D05": "certificate",
    "D06": "image", "D07": "fr_info", "D08": "manual", "D09": "other", "D10": "manual",
    "D11": "calculation_guide", "D12": "product_sheet", "D13": "calculation_guide", "D14": "warranty", "D15": "excel",
}
