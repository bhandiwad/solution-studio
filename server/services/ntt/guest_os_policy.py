"""Versioned guest lifecycle planning assumptions, never application certification."""
import re

VERSION = 'guest-os-support-2026-10-16-v2'
AS_OF = '2026-10-16'
MATRIX = 'https://access.redhat.com/articles/4234591'
LIFECYCLES = {
    'rhel': 'https://access.redhat.com/support/policy/updates/errata',
    'ubuntu': 'https://ubuntu.com/about/release-cycle',
    'sles': 'https://www.suse.com/lifecycle/',
    'centos': 'https://www.centos.org/centos-linux/',
}
RHEL9_LIFECYCLE = {
    'maintenance_support_end': '2032-05-31',
    'basis': 'Published major-release maintenance horizon; requires maintained minor releases and an active subscription. Dates remain subject to vendor change.',
    'source': 'https://www.redhat.com/tracks/_pfcdn/assets/10330/contents/563645/d92b47df-03e7-4ed5-a98f-36ab33fa0c37.pdf',
    'published': '2023-05', 'checked_on': AS_OF,
}
BOUNDARY = ('Planning assumes a maintained x86-64 guest, valid guest subscriptions and a compatible supported target release. '
            'Application, device-driver and vendor certification remain separate reviews.')


def planning_guest_os(value, target='openshift_virtualization'):
    """Retain the reported OS; suggest a maintained target only for missing releases."""
    result = assess_guest_os(value, target)
    proposed = None
    if result['family'] == 'ubuntu' and result['version'] is None:
        proposed = 'Ubuntu Linux 24.04 LTS (64-bit)'
    elif result['family'] == 'sles' and result['version'] == '15':
        proposed = 'SUSE Linux Enterprise 15 SP7 (64-bit)'
    if proposed and target == 'openshift_virtualization':
        plan = assess_guest_os(proposed, target)
        plan.update(guest_os=value, proposed_guest_os=proposed, confirmed=False,
                    action='Plan '+proposed+'; discover the installed release and any upgrade work before migration.')
        return plan
    return result


def assess_guest_os(value, target='openshift_virtualization'):
    """No current-date or provider call: the policy revision pins every result."""
    text = str(value or '').strip()
    normalized = text.lower()
    result = {'policy_version': VERSION, 'as_of': AS_OF, 'guest_os': text or None,
              'status': 'version_required', 'label': 'Guest OS version needed', 'family': None, 'version': None,
              'lifecycle_state': 'unknown', 'minimum_target_version': None, 'support_tier': None,
              'support_end': None, 'confirmed': False, 'assumption': BOUNDARY,
              'action': 'Specify the guest OS family and version.', 'sources': []}
    if re.search(r'32[- ]?bit|\barm(?:64)?\b|aarch64|s390', normalized):
        result.update(status='review_required', label='Guest architecture review',
                      action='Confirm the guest CPU architecture matches the selected target host and support matrix.')
        return result

    def set_result(family, version, status, label, action, *, minimum=None, end=None, tier='certified', lifecycle=None):
        result.update(family=family, version=version, status=status, label=label, action=action,
                      minimum_target_version=minimum, support_end=end, support_tier=tier,
                      lifecycle_state=lifecycle or ('supported' if status == 'assumed_supported' else 'review_required'))
        url = ('https://learn.microsoft.com/en-us/lifecycle/products/windows-server-' + version.lower().replace(' ', '-')
               if family == 'windows_server' and version else LIFECYCLES.get(family))
        result['sources'] = [{'title': 'Vendor lifecycle policy', 'url': url}] if url else []
        if target == 'openshift_virtualization':
            result['sources'].append({'title': 'OpenShift Virtualization guest support matrix', 'url': MATRIX})
        else:
            # A guest lifecycle cannot establish a provider image or licence mapping.
            result.update(status='review_required', label='Target guest mapping needed', support_tier='vendor_lifecycle_only',
                          minimum_target_version=None,
                          action='Confirm the selected provider image, BYOL rights and guest support for ' + (text or family) + '.')
        return result

    match = re.search(r'(?:red hat enterprise linux|rhel)\s*(\d+)(?:\.(\d+))?', normalized)
    if match:
        major, minor = match.group(1), match.group(2)
        version = major + ('.' + minor if minor else '')
        if major in ('8', '9', '10'):
            if minor and not (major == '8' and minor == '10'):
                return set_result('rhel', version, 'review_required', 'RHEL minor-release support',
                                  'Confirm the maintained minor release or EUS/ELS entitlement for RHEL ' + version + '.')
            policy = set_result('rhel', version, 'assumed_supported', 'Assumed supported',
                                'Use a maintained RHEL minor release; confirm subscriptions and guest drivers during delivery review.',
                                minimum={'8': '4.8', '9': '4.12', '10': '4.16'}[major],
                                end=RHEL9_LIFECYCLE['maintenance_support_end'] if major == '9' else None)
            if major == '9':
                policy['lifecycle_reference'] = dict(RHEL9_LIFECYCLE)
                policy['sources'].append({'title': 'Red Hat published RHEL 9 lifecycle dates', 'url': RHEL9_LIFECYCLE['source']})
            return policy
        return set_result('rhel', version, 'review_required', 'Legacy RHEL support',
                          'Plan an OS upgrade or record the applicable extended-support entitlement.', lifecycle='standard_support_ended')
    if 'red hat' in normalized or re.search(r'\brhel\b', normalized):
        return set_result('rhel', None, 'version_required', 'RHEL version needed', 'Specify the RHEL major release and any pinned minor release.')

    match = re.search(r'windows server\s*(20\d{2})(?:\s*(r2))?', normalized)
    if match:
        year = match.group(1)
        version = year + (' R2' if match.group(2) else '')
        ends = {'2016': '2027-01-12', '2019': '2029-01-09', '2022': '2031-10-14', '2025': '2034-11-14'}
        if year in ('2019', '2022', '2025'):
            return set_result('windows_server', version, 'assumed_supported', 'Assumed supported',
                              'Confirm Windows licensing and VirtIO drivers during delivery review.',
                              minimum={'2019': '4.8', '2022': '4.14', '2025': '4.17'}[year], end=ends[year])
        if year == '2016':
            return set_result('windows_server', version, 'review_required', 'Windows support ending soon',
                              'Windows Server 2016 extended support ends 12 January 2027. Record an upgrade or supported transition plan.',
                              minimum='4.8', end=ends[year], lifecycle='support_ending_soon')
        return set_result('windows_server', version, 'review_required', 'Legacy Windows support',
                          'Standard support has ended. Plan an upgrade or record a valid target-specific support exception.',
                          end='2023-10-10' if year == '2012' else None, tier='known_to_run', lifecycle='standard_support_ended')
    if 'windows' in normalized:
        return set_result('windows_server', None, 'version_required', 'Windows edition needed', 'Specify Windows Server edition and release.')

    if 'ubuntu' in normalized:
        match = re.search(r'\b(\d{2}\.\d{2})\b', normalized)
        version = match.group(1) if match else None
        if version in ('22.04', '24.04'):
            return set_result('ubuntu', version, 'assumed_supported', 'Assumed supported',
                              'Use a maintained LTS release and confirm the Canonical support subscription.',
                              minimum='4.15', tier='commercial_vendor_supported')
        return set_result('ubuntu', version, 'review_required' if version else 'version_required',
                          'Ubuntu support entitlement' if version else 'Ubuntu release needed',
                          'Confirm Ubuntu Pro/ESM entitlement or upgrade to a maintained LTS release.' if version else
                          'Specify the Ubuntu release, for example 22.04 LTS or 24.04 LTS.', tier='commercial_vendor_supported')
    if 'suse' in normalized or 'sles' in normalized:
        match = re.search(r'(?:enterprise(?:\s+(?:server|linux|system))?|sles)\s*(\d+)(?:\s*sp\s*(\d+))?', normalized)
        major, pack = (match.group(1), match.group(2)) if match else (None, None)
        version = major + (' SP' + pack if pack else '') if major else None
        if major == '15' and pack == '7':
            return set_result('sles', version, 'assumed_supported', 'Assumed supported',
                              'Confirm SUSE subscription and guest drivers during delivery review.', minimum='4.18',
                              end='2031-07-31', tier='commercial_vendor_supported')
        return set_result('sles', version, 'review_required' if pack else 'version_required',
                          'SLES support entitlement' if pack else 'SLES service pack needed',
                          'Confirm the SLES service pack and applicable SUSE support/LTSS entitlement.', tier='commercial_vendor_supported')
    if 'centos' in normalized:
        return set_result('centos', '7' if re.search(r'\b7\b', normalized) else None, 'review_required',
                          'Legacy CentOS support' if re.search(r'\b7\b', normalized) else 'CentOS release review',
                          'CentOS Linux 7 ended support on 30 June 2024 and was removed from the OpenShift guest matrix in 4.18. Plan an upgrade or approved support exception.'
                          if re.search(r'\b7\b', normalized) else 'Confirm the exact CentOS distribution and release, then its target support.',
                          end='2024-06-30' if re.search(r'\b7\b', normalized) else None,
                          tier='community', lifecycle='standard_support_ended' if re.search(r'\b7\b', normalized) else 'unknown')
    return result
