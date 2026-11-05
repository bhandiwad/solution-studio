"""Decimal tax calculations over a pinned server-calculated commercial result."""
from decimal import Decimal, ROUND_HALF_UP


def tax_summary(pricing):
    rate=Decimal('0.18')
    result={'currency':pricing.get('currency','INR'),'gst_percent':18,'basis':'Ex-tax catalogue amounts; 18% GST planning assumption, subject to Finance confirmation.','complete':pricing['complete']}
    for field in ('monthly','setup','contract'):
        base=Decimal(str(pricing[field])).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        tax=(base*rate).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        result[field]={'ex_tax':str(base),'gst':str(tax),'including_gst':str(base+tax)}
    return result
