"""Bounded, camera-free TURN allocation checks using the configured credentials."""
import asyncio
from threading import Lock


_probe_lock = Lock()


async def _allocate(relay):
    from aioice import stun, turn

    closed = asyncio.Event()

    class ProbeProtocol(asyncio.DatagramProtocol):
        def connection_lost(self, error):
            closed.set()

    try:
        transport, _ = await asyncio.wait_for(turn.create_turn_endpoint(
            ProbeProtocol, server_addr=relay["turn_server"], username=relay["turn_username"],
            password=relay["turn_password"], ssl=relay["turn_ssl"],
            transport=relay["turn_transport"], lifetime=30,
        ), timeout=8)
    except stun.TransactionFailed as error:
        code = error.response.error_code
        return False, f"TURN server rejected the allocation (error {code if isinstance(code, int) else 'unknown'})."
    except (TimeoutError, stun.TransactionTimeout):
        return False, "TURN allocation timed out. The relay may be unreachable from the application server."
    except OSError as error:
        return False, f"TURN connection failed ({type(error).__name__})."
    except Exception as error:
        return False, f"TURN allocation failed ({type(error).__name__})."
    transport.close()
    try:
        await asyncio.wait_for(closed.wait(), timeout=3)
    except TimeoutError:
        return True, "TURN allocation succeeded; release acknowledgement timed out. No video was sent."
    return True, "TURN allocation succeeded and was released. No video was sent."


def check_relay(config):
    """Report the same first TURN endpoint aiortc uses, without exposing its identity."""
    from aiortc.rtcicetransport import connection_kwargs
    from streamlit_webrtc.config import compile_rtc_configuration

    relay = connection_kwargs(compile_rtc_configuration(config).iceServers)
    if "turn_server" not in relay:
        return False, "No supported TURN relay is configured."
    if not _probe_lock.acquire(blocking=False):
        return False, "A relay check is already running. Try again shortly."
    try:
        protocol = "TLS" if relay["turn_ssl"] else relay["turn_transport"].upper()
        success, result = asyncio.run(_allocate(relay))
        return success, f"Server {protocol} port {relay['turn_server'][1]} · {result}"
    finally:
        _probe_lock.release()
