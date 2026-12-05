"""OAuth device authorization polling."""

import time


def wait_for_token(device, client_id, post, *, clock=time.monotonic, sleep=time.sleep):
    try:
        code = device['device_code']
        expires_in = int(device['expires_in'])
        interval = int(device.get('interval', 5))
        if not isinstance(code, str) or not code or expires_in <= 0 or interval <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError('Invalid device authorization response') from error

    deadline = clock() + expires_in
    while True:
        remaining = deadline - clock()
        if remaining <= interval:
            raise RuntimeError('Device authorization expired; start login again')
        sleep(interval)
        if clock() >= deadline:
            raise RuntimeError('Device authorization expired; start login again')
        try:
            response = post({'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
                             'device_code': code, 'client_id': client_id})
        except TimeoutError:
            interval *= 2
            continue
        if not isinstance(response, dict):
            raise RuntimeError('Invalid token response')
        error = response.get('error')
        if error == 'authorization_pending':
            continue
        if error == 'slow_down':
            interval += 5
            continue
        if error:
            raise RuntimeError(f'Device authorization failed: {error}')
        return response
