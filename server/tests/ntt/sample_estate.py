"""Representative legacy estate for pricing, validation and migration regression tests."""
from services.ntt.domain import validate
from services.ntt.catalog import template
from services.ntt.catalog_legacy import PRICEBOOK
from services.ntt.requirements import capture_explicit

def sample_estate(name,mode,brief,discount=0):
    return validate(capture_explicit(dict(name=name,brief=brief,mode=mode,region='Mumbai',term=36,discount=discount,answers={'workload':brief[:1000]} if brief.strip() else {},facts={},evidence={},pricebook=PRICEBOOK,**template(mode)),brief))
