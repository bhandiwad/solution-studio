from copy import deepcopy
import json
from pathlib import Path

import pytest
from services.ntt import cloud_price


def test_snapshot_pins_all_three_providers_with_provenance():
    snapshot=cloud_price.load_snapshot()
    assert len(snapshot['offers'])==12
    assert {row['provider'] for row in snapshot['offers']}=={'aws','azure','gcp'}
    assert all(row['source_sha256'] and row['retrieved_at'] for row in snapshot['sources'])
    assert cloud_price.lookup_price('aws','ap-south-1','m6i.xlarge')['rate']=='0.2020000000'
    assert cloud_price.lookup_price('azure','centralindia','Standard_D4s_v5')['rate']=='0.202'
    assert cloud_price.lookup_price('gcp','asia-south1','e2-standard-4')['rate']=='0.16096872'


def test_public_cost_is_not_a_selling_price_or_floor():
    item=cloud_price.catalog_items('aws')[1]
    assert item['price'] is None and item['floor'] is None
    assert item['reservation_rates']=={}
    assert item['public_cost_currency']=='USD'
    assert item['public_cost_monthly']=='147.46'


def test_decimal_cost_reproducible_offline():
    lines=[{'provider':'gcp','region':'asia-south1','sku':'e2-standard-4','quantity':10,'hours':730}]
    result=cloud_price.price_lines(lines)
    assert result['priced_subtotal']=='1175.07'
    assert result['complete'] and not result['quote_ready']
    assert result==cloud_price.price_lines(deepcopy(lines))


@pytest.mark.parametrize('override',[{'region':'us-east-1'},{'sku':'m99.super'},{'purchase_option':'reserved_1_year'},{'operating_system':'windows'},{'tenancy':'dedicated'}])
def test_unknown_dimensions_are_unpriced(override):
    args={'provider':'aws','region':'ap-south-1','sku':'m6i.xlarge',**override}
    assert cloud_price.lookup_price(**args)['status']=='unpriced'


def test_unknown_or_currency_mismatch_never_zero_complete():
    line={'provider':'aws','region':'ap-south-1','sku':'m6i.xlarge','quantity':1,'hours':730}
    result=cloud_price.price_lines([line],expected_currency='INR')
    assert not result['complete'] and result['lines'][0]['total'] is None
    assert cloud_price.price_lines([])['complete'] is False


def test_integrity_failure_blocks_prices(tmp_path,monkeypatch):
    for file in cloud_price.DATA_DIR.iterdir():
        (tmp_path/file.name).write_bytes(file.read_bytes())
    path=tmp_path/(cloud_price.SNAPSHOT_ID+'.json')
    path.write_text(path.read_text().replace('0.2020000000','0.0020000000'))
    monkeypatch.setattr(cloud_price,'DATA_DIR',tmp_path)
    with pytest.raises(ValueError,match='integrity'):
        cloud_price.load_snapshot()
    with pytest.raises(ValueError,match='not available'):
        cloud_price.load_snapshot('../../other')


@pytest.mark.parametrize('value',[-1,True,'NaN','Infinity',None])
def test_bad_inputs_rejected(value):
    with pytest.raises(ValueError):
        cloud_price.price_lines([{'quantity':value,'hours':730}])


def test_mapping_keeps_unmatched_or_unknown_workloads_visible():
    assert cloud_price.map_workload({'vcpu':None,'ram_gib':16},'aws','ap-south-1')['status']=='unmapped'
    assert cloud_price.map_workload({'vcpu':64,'ram_gib':1024},'aws','ap-south-1')['status']=='unmapped'
    fit=cloud_price.map_workload({'vcpu':3,'ram_gib':12},'aws','ap-south-1')
    assert fit['status']=='proposed' and fit['item']['sku']=='m6i.xlarge'


def test_windows_inventory_never_receives_linux_cost_mapping():
    result=cloud_price.map_workload({'vcpu':4,'ram_gib':16,'guest_os':'Microsoft Windows Server 2022'},'aws','ap-south-1')
    assert result['status']=='unmapped' and 'Windows' in result['reason']
    linux=cloud_price.map_workload({'vcpu':4,'ram_gib':16,'guest_os':'Red Hat Enterprise Linux 9'},'aws','ap-south-1')
    assert linux['status']=='proposed'
    unknown=cloud_price.map_workload({'vcpu':4,'ram_gib':16},'aws','ap-south-1')
    assert unknown['status']=='proposed' and 'Linux' in unknown['assumptions'][0]
