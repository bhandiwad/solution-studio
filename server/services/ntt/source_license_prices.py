"""Historical source-estate references, never target SKUs or current renewal offers.

CPU prices refer to legacy per-processor licences, each covering up to 32 physical
cores on one CPU. vCenter prices are per instance. Monetary values remain decimal
strings in their original currencies; the caller owns evidence-backed conversion.
"""

VERSION = 'source-licence-prices-2026-10-16-v1'

HISTORICAL_SUPPORT_CAVEAT = (
    'Historical 2023 Production Support and Subscription estimate, not a current renewal offer. '
    'Broadcom announced the end of perpetual SnS renewals in December 2023; existing support '
    'continues only under the applicable contract. Licence expiry Never does not prove active support. '
    'Replace this estimate with the customer contract or invoice before a definitive commercial comparison.'
)
SUPPORT_POLICY_URL = 'https://www.broadcom.com/company/news/articles/cloud/vmware-by-broadcom-business-transformation'

_PURCHASE_URL = 'https://www.delltechnologies.com/asset/en-us/products/multi-product/legal-pricing/nvp-mnwnc-109-price-list-3rd-party-2023-03.pdf'
_SUPPORT_QUOTE_URL = 'https://smlouvy.gov.cz/smlouva/soubor/31997491/P%C5%99%C3%ADloha%20k%20DO-7856-2023-OKT.pdf'

LEGACY_PRICES = {
    'vsphere_enterprise_plus': {
        'annual_rate': '988', 'annual_currency': 'USD',
        'replacement_rate': '3950', 'replacement_currency': 'USD',
        'reference': {
            'url': 'https://www.carkw.com/site/assets/files/2467/03-16-2023_packet.pdf',
            'evidence': 'Historical public supplier quote dated 1 February 2023, Central Arkansas Water board packet page 15: '
                        'VS8-EPL-P-SSS-C Production Support for vSphere 8 Enterprise Plus, USD 988 list per processor for one year. '
                        'Historical planning reference; not current renewal pricing.',
            'version': 'caw-supplier-quote-2023-02-01', 'as_of': '2023-02-01',
        },
        'replacement_reference': {
            'url': _PURCHASE_URL,
            'evidence': 'Dell EMC NASPO ValuePoint pricebook effective 3 April 2023: VS8-EPL-C, USD 3,950 list per processor licence. '
                        'Historical one-time acquisition value, not an annual fee or a current purchase offer.',
            'version': 'dell-emc-naspo-2023-04-03', 'as_of': '2023-04-03',
        },
        'caveat': HISTORICAL_SUPPORT_CAVEAT,
    },
    'vsphere_standard': {
        'annual_rate': '353.22', 'annual_currency': 'EUR',
        'replacement_rate': '1095', 'replacement_currency': 'USD',
        'reference': {
            'url': _SUPPORT_QUOTE_URL,
            'evidence': 'VMware-authored quote dated 1 June 2023, published in the Czech government contract registry: '
                        'VS8-STD-P-SSS-C, annual Production Support list EUR 353.22 per processor; coverage 2 October 2023 to 1 October 2024. '
                        'Historical regional planning reference; not current renewal pricing.',
            'version': 'vmware-sns-quote-2023-06-01', 'as_of': '2023-06-01',
        },
        'replacement_reference': {
            'url': _PURCHASE_URL,
            'evidence': 'Dell EMC NASPO ValuePoint pricebook effective 3 April 2023: VS8-STD-C, USD 1,095 list per processor licence. '
                        'Historical one-time acquisition value, not an annual fee or a current purchase offer.',
            'version': 'dell-emc-naspo-2023-04-03', 'as_of': '2023-04-03',
        },
        'caveat': HISTORICAL_SUPPORT_CAVEAT,
    },
    'vcenter_standard': {
        'annual_rate': '1536.28', 'annual_currency': 'EUR',
        'replacement_rate': '6175', 'replacement_currency': 'USD',
        'reference': {
            'url': _SUPPORT_QUOTE_URL,
            'evidence': 'VMware-authored quote dated 1 June 2023, published in the Czech government contract registry: '
                        'VCS8-STD-P-SSS-C, annual Production Support list EUR 1,536.28 per vCenter Server 8 Standard instance; '
                        'coverage 2 October 2023 to 1 October 2024. Historical regional planning reference; not current renewal pricing.',
            'version': 'vmware-sns-quote-2023-06-01', 'as_of': '2023-06-01',
        },
        'replacement_reference': {
            'url': _PURCHASE_URL,
            'evidence': 'Dell EMC NASPO ValuePoint pricebook effective 3 April 2023: VCS8-STD-C, USD 6,175 list per instance. '
                        'Historical one-time acquisition value, not an annual fee or a current purchase offer.',
            'version': 'dell-emc-naspo-2023-04-03', 'as_of': '2023-04-03',
        },
        'caveat': HISTORICAL_SUPPORT_CAVEAT,
    },
}
