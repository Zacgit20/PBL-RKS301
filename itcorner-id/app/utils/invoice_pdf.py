from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.utils import format_rupiah


def _build_brand_logo():
    """Bangun logo vektor sederhana ITCorner.id untuk header nota PDF."""
    drawing = Drawing(40, 40)
    drawing.add(
        Rect(
            0,
            4,
            36,
            32,
            rx=6,
            ry=6,
            fillColor=colors.HexColor("#2563eb"),
            strokeColor=colors.HexColor("#1d4ed8"),
            strokeWidth=1,
        )
    )
    drawing.add(
        String(
            18,
            15,
            "ITC",
            fontName="Helvetica-Bold",
            fontSize=12,
            fillColor=colors.white,
            textAnchor="middle",
        )
    )
    return drawing


def generate_order_invoice_pdf(order, user, payment):
    """Hasilkan file PDF Nota Pembelian di memori dari data aktual pesanan."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=36,
        bottomMargin=36,
        title=f"Nota Pembelian {order.id}",
    )

    styles = getSampleStyleSheet()
    brand_style = ParagraphStyle(
        "BrandName",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=16,
        textColor=colors.HexColor("#0f172a"),
        leading=20,
    )
    tagline_style = ParagraphStyle(
        "BrandTagline",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        textColor=colors.HexColor("#64748b"),
        leading=12,
    )
    title_right_style = ParagraphStyle(
        "InvoiceTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=15,
        textColor=colors.HexColor("#1e293b"),
        alignment=2,
        leading=19,
    )
    order_ref_style = ParagraphStyle(
        "OrderRef",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        alignment=2,
        leading=13,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor("#1e293b"),
        leading=12,
    )
    footer_style = ParagraphStyle(
        "FooterText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        alignment=1,
        leading=14,
    )

    brand_block = Table(
        [[
            _build_brand_logo(),
            [
                Paragraph("ITCorner.id", brand_style),
                Paragraph(
                    "Teknologi yang tepat. Untuk setiap kebutuhan.",
                    tagline_style,
                ),
            ],
        ]],
        colWidths=[44, 240],
    )
    brand_block.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    header_table = Table(
        [[
            brand_block,
            [
                Paragraph("NOTA PEMBELIAN", title_right_style),
                Paragraph(escape(str(order.id)), order_ref_style),
            ],
        ]],
        colWidths=[315, 200],
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.HexColor("#cbd5e1")),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    order_date = (
        order.created_at.strftime("%d %b %Y, %H:%M")
        if order.created_at
        else "-"
    )
    customer_name = user.name if user and user.name else "-"
    payment_method = payment.method if payment and payment.method else "-"
    payment_status = (
        payment.status if payment and payment.status else "Belum tersedia"
    )
    shipping_text = (
        f"{escape(str(order.recipient_name or '-'))} ({escape(str(order.recipient_phone or '-'))})<br/>"
        f"{escape(str(order.shipping_address or '-'))}, {escape(str(order.district or '-'))}, "
        f"{escape(str(order.city or '-'))}, {escape(str(order.province or '-'))} {escape(str(order.postal_code or '-'))}"
    )

    info_rows = [
        ["Nomor Pesanan", str(order.id), "Nama Pelanggan", str(customer_name)],
        ["Tanggal Pesanan", order_date, "Metode Pembayaran", str(payment_method)],
        ["Status Pesanan", str(order.status), "Status Pembayaran", str(payment_status)],
    ]
    info_table = Table(info_rows, colWidths=[95, 160, 105, 155])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#475569")),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor("#475569")),
        ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (3, 0), (3, -1), colors.HexColor("#0f172a")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    shipping_table = Table(
        [[
            Paragraph("<b>Alamat Pengiriman</b>", cell_style),
            Paragraph(shipping_text, cell_style),
        ]],
        colWidths=[115, 400],
    )
    shipping_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    item_rows = [["Produk", "Jumlah", "Harga Satuan", "Subtotal"]]
    subtotal_amount = Decimal("0")

    for item in order.items:
        product_name = (
            item.product.name
            if item.product
            else "Produk tidak tersedia"
        )
        quantity = item.quantity or 0
        unit_price = item.price_at_purchase or Decimal("0")
        item_subtotal = unit_price * quantity
        subtotal_amount += item_subtotal

        item_rows.append([
            Paragraph(escape(str(product_name)), cell_style),
            str(quantity),
            format_rupiah(unit_price),
            format_rupiah(item_subtotal),
        ])

    if len(item_rows) == 1:
        item_rows.append(["Tidak ada rincian produk.", "-", "-", "-"])

    items_table = Table(item_rows, repeatRows=1, colWidths=[255, 55, 100, 105])
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white,
            colors.HexColor("#f8fafc"),
        ]),
        ("ALIGN", (1, 1), (1, -1), "CENTER"),
        ("ALIGN", (2, 1), (3, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    shipping_fee = order.shipping_fee or Decimal("0")
    total_amount = order.total_amount or Decimal("0")

    summary_rows = [
        ["", "Subtotal", format_rupiah(subtotal_amount)],
        ["", "Ongkos Kirim", format_rupiah(shipping_fee)],
        ["", "Total Pembayaran", format_rupiah(total_amount)],
    ]
    summary_table = Table(summary_rows, colWidths=[285, 125, 105])
    summary_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (1, 0), (2, -1), "RIGHT"),
        ("TEXTCOLOR", (1, 0), (1, 1), colors.HexColor("#475569")),
        ("TEXTCOLOR", (2, 0), (2, 1), colors.HexColor("#0f172a")),
        ("LINEABOVE", (1, 2), (2, 2), 1.0, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (1, 2), (2, 2), colors.HexColor("#eff6ff")),
        ("FONTNAME", (1, 2), (2, 2), "Helvetica-Bold"),
        ("TEXTCOLOR", (1, 2), (2, 2), colors.HexColor("#1d4ed8")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    elements = [
        header_table,
        Spacer(1, 14),
        info_table,
        Spacer(1, 10),
        shipping_table,
        Spacer(1, 14),
        items_table,
        Spacer(1, 10),
        summary_table,
        Spacer(1, 24),
        Paragraph(
            "<b>Terima kasih telah berbelanja di ITCorner.id!</b><br/>"
            "Simpan nota pembelian ini sebagai bukti transaksi Anda.",
            footer_style,
        ),
    ]

    document.build(elements)
    buffer.seek(0)
    return buffer
