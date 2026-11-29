import pytest
from app.infrastructure.pdf import pdf_service


def test_legacy_invoice_pdf_does_not_echo_organization_tax_identifier(monkeypatch):
    service = pdf_service.PDFService()
    if not service.available:
        pytest.skip("reportlab is not installed")

    identifier = "TCKN-PDF-DO-NOT-DISCLOSE"
    paragraph_text = []
    original_paragraph = pdf_service.Paragraph

    def capture_paragraph(text, *args, **kwargs):
        paragraph_text.append(str(text))
        return original_paragraph(text, *args, **kwargs)

    monkeypatch.setattr(pdf_service, "Paragraph", capture_paragraph)
    pdf = service.generate_invoice(
        {"invoice_number": "INV-TEST"},
        {"name": "Synthetic school", "tax_number": identifier, "tax_office": "Test office"},
    )

    assert pdf is not None
    assert all(identifier not in text for text in paragraph_text)
