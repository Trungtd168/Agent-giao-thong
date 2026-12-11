def clarify_speed(meaning: str, citations: list[str], actual_speed: float | None):
    """Handle missing evidence or speed for an already identified speed-limit sign."""
    if not meaning or not citations:
        return {
            "status": "insufficient_evidence",
            "answer": "Chưa có đủ căn cứ để xác minh ý nghĩa biển.",
            "citations": [],
            "fine": None,
        }
    if actual_speed is None:
        return {
            "status": "partial",
            "answer": f"{meaning} Khi đó xe chạy bao nhiêu km/h?",
            "citations": citations,
            "fine": None,
        }
    return None  # Caller continues with the verified penalty lookup.