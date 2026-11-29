"""Offline RT-860G configuration byte patcher."""
FIELDS = {'contrast': (220,30), 'squelch': (223,10), 'tx_mic': (226,31), 'rx_speaker': (227,63), 'rx_dac': (228,15), 'brightness': (237,6)}

def decode(data):
    if len(data) != 4096: raise ValueError('Invalid configuration size')
    return {name: data[offset] for name,(offset,maximum) in FIELDS.items()}

def patch(data, changes):
    decode(data)
    if not isinstance(changes,dict) or not changes: raise ValueError('Empty or invalid intent')
    result = bytearray(data)
    for name,value in changes.items():
        if name not in FIELDS: raise ValueError('Unknown setting')
        offset,maximum = FIELDS[name]
        if type(value) is not int or not 0 <= value <= maximum: raise ValueError('Invalid setting value')
        result[offset] = value
    return bytes(result)
