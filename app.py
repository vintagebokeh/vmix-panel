"""
vMix Control Gateway - FastAPI Backend (Version 2.0 Stable Architecture)
Runs on Raspberry Pi (tested on Pi5), port 5050
"""

import json
import logging
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from vmix_client import VMixClient

# Logging setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Config file path
CONFIG_PATH = Path(__file__).parent / "config.json"

# Global variables
config: Dict[str, Any] = {}
vmix_client: Optional[VMixClient] = None
websocket_connections = []
event_loop = None

class VMixSettings(BaseModel):
    ip: str
    port: int
    heartbeat_interval: int = 2
    auto_reconnect: bool = True


class VolumeControl(BaseModel):
    input_id: int
    volume: int


class SMCMidiData(BaseModel):
    control_type: str
    channel: int
    midi_value: int
    value_percent: int
    button_type: str = ""
    is_pressed: bool = False


def load_config():
    """Load configuration from JSON file"""
    global config
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r") as f:
            config = json.load(f)
        # 🛠️ ป้องกันกรณีไฟล์เก่าจำค่าผิด: บังคับแก้พอร์ตเป็น 8099 ทันทีเพื่อความปลอดภัยของระบบ [cite: 2026-06-07]
        if config.get("vmix_port") == 8089:
            config["vmix_port"] = 8099
            save_config()
    else:
        # Default config - ปรับปรุงพอร์ต TCP ตัวจริง 8099 [cite: 2026-06-07]
        config = {
            "vmix_ip": "192.168.1.30",
            "vmix_port": 8099,
            "web_port": 5050,
            "heartbeat_interval": 2,
            "auto_reconnect": True,
            "connection_timeout": 5,
            "mock_mode": False
        }
        save_config()
    return config


def save_config():
    """Save configuration to JSON file"""
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)
    logger.info("Config saved")


def on_vmix_status_change(connected: bool, host: str, port: int):
    """Callback when vMix connection status changes"""
    logger.info(f"vMix status changed: {'Connected' if connected else 'Disconnected'} to {host}:{port}")

    # Notify all WebSocket clients (safe from VMixClient threads)
    global event_loop
    for ws in websocket_connections[:]:
        try:
            if event_loop:
                fut = asyncio.run_coroutine_threadsafe(
                    ws.send_json({
                        "type": "connection_status",
                        "connected": connected,
                        "host": host,
                        "port": port
                    }),
                    event_loop
                )
                try:
                    fut.result(timeout=0.5)
                except Exception:
                    pass
            else:
                asyncio.create_task(ws.send_json({
                    "type": "connection_status",
                    "connected": connected,
                    "host": host,
                    "port": port
                }))
        except Exception:
            if ws in websocket_connections:
                websocket_connections.remove(ws)

# แก้ไขฟังก์ชันนี้ใน app.py เพื่อส่งกระจายสัญญานปุ่มกดให้สมบูรณ์ครับ
async def broadcast_smc_midi_to_frontend(payload: dict):
    """ส่งกระจายสัญญาณจากบอร์ด SMC-Mixer แบบปลอดภัย ไม่บล็อกลูปหลัก (v3.3 ลีนขั้นสุด)"""
    # 🎯 เพิ่มบรรทัดนี้เพื่อส่องแพ็กเก็ตดิบที่กำลังจะส่งออกอากาศไปหน้าบ้าน
    print(f"📡 หลังบ้านกำลังจะพ่นข้อมูลลงท่อ WebSocket -> ข้อมูลคือ: {payload}")
    
    import asyncio
    if not websocket_connections:
        return
        
    # 🔒 ล็อกคีย์ข้อมูลกระจายออกอากาศให้ครบถ้วนทุก Components
    message = {
        "type": "smc_midi",
        "control_type": payload.get("control_type"),
        "channel": payload.get("channel"),
        "midi_value": payload.get("midi_value"),
        "value_percent": payload.get("value_percent"),
        "button_type": payload.get("button_type"),
        "is_pressed": payload.get("is_pressed") # ✨ ฝังท่อส่งสัญญาณกดติด-ดับตรงนี้ครับ!
    }
    
    async def send_to_ws(ws):
        try:
            await ws.send_json(message)
        except Exception:
            if ws in websocket_connections:
                websocket_connections.remove(ws)

    tasks = [asyncio.create_task(send_to_ws(ws)) for ws in websocket_connections]
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def init_vmix_client():
    """Initialize or reinitialize vMix client with current config"""
    global vmix_client
    if vmix_client:
        vmix_client.disconnect()
    
    vmix_client = VMixClient(
        host=config["vmix_ip"],
        port=config["vmix_port"],
        on_status_change=on_vmix_status_change,
        heartbeat_interval=config.get("heartbeat_interval", 2)
    )
    
    if config.get("auto_reconnect", True):
        vmix_client.connect()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global event_loop
    event_loop = asyncio.get_running_loop()
    load_config()
    init_vmix_client()
    logger.info(f"vMix Control Gateway started on port {config['web_port']}")
    yield
    if vmix_client:
        vmix_client.disconnect()
    event_loop = None


app = FastAPI(title="vMix Control Gateway", lifespan=lifespan)

static_path = Path(__file__).parent / "static"
if static_path.exists():
    app.mount("/static", StaticFiles(directory=str(static_path)), name="static")


# ============ API Endpoints ============

@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve main HTML page"""
    index_path = static_path / "index.html"
    if index_path.exists():
        with open(index_path, "r") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>vMix Control Gateway</h1><p>Static files not found</p>")


@app.get("/api/config")
async def get_config():
    """Get current configuration"""
    return {
        "vmix_ip": config["vmix_ip"],
        "vmix_port": config["vmix_port"],
        "heartbeat_interval": config.get("heartbeat_interval", 2),
        "auto_reconnect": config.get("auto_reconnect", True),
        "web_port": config["web_port"],
        "connected": vmix_client.connected if vmix_client else False
    }


@app.post("/api/config")
async def update_config(settings: VMixSettings):
    """Update configuration"""
    global config
    config["vmix_ip"] = settings.ip
    config["vmix_port"] = settings.port
    config["heartbeat_interval"] = settings.heartbeat_interval
    config["auto_reconnect"] = settings.auto_reconnect
    save_config()
    init_vmix_client()
    return {"status": "ok", "message": "Config updated, reconnecting..."}


@app.post("/api/test-connection")
async def test_connection():
    """Test connection to vMix"""
    if not vmix_client:
        return {"connected": False, "message": "Client not initialized"}
    success = vmix_client.connect()
    return {
        "connected": success,
        "host": config["vmix_ip"],
        "port": config["vmix_port"],
        "message": "Connected successfully" if success else "Connection failed"
    }


@app.post("/api/vmix/reconnect")
async def api_reconnect():
    """Force reconnect to vMix"""
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.connect()
    return {
        "status": "ok" if success else "error",
        "connected": success,
        "message": "Reconnected successfully" if success else "Reconnect failed"
    }


@app.get("/api/status")
async def get_status():
    """Get current vMix status"""
    if not vmix_client:
        return {"connected": False}
    return {
        "connected": vmix_client.connected,
        "host": config["vmix_ip"],
        "port": config["vmix_port"]
    }


# ============ Transport Controls ============

@app.post("/api/vmix/transport/{action}")
async def api_transport(action: str):
    """Transport controls สำหรับควบคุมรายการหลัก (รองรับคำสั่งจากหน้าบ้านทุกเวอร์ชัน)"""
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    
    # 🧮 ตรรกะดักจับและตัดแปลงคำสัญญานเพื่อให้เข้าล็อกกับหน้าบ้าน
    if action in ["play", "play_program"]:
        success = vmix_client.play_program() if hasattr(vmix_client, 'play_program') else vmix_client.play()
    elif action in ["pause", "pause_program"]:
        success = vmix_client.pause_program() if hasattr(vmix_client, 'pause_program') else vmix_client.pause()
    elif action in ["stop", "restart_program"]:
        success = vmix_client.restart_program() if hasattr(vmix_client, 'restart_program') else vmix_client.stop()
    else:
        raise HTTPException(status_code=400, detail="Action must be 'play', 'pause', or 'stop'")
    
    return {"status": "ok", "command": f"transport/{action}", "success": success}


@app.post("/api/vmix/ftb/toggle")
async def api_ftb_toggle():
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.ftb_toggle()
    return {"status": "ok", "command": "ftb_toggle", "success": success}


# ============ Transition & Overlay APIs ============

@app.post("/api/vmix/transition/{effect}")
async def api_transition(effect: str):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.transition(effect)
    return {"status": "ok", "command": f"transition/{effect}", "success": success}


@app.post("/api/vmix/overlay/{num}/{action}")
async def api_overlay(num: int, action: str):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    
    if action == "on":
        success = vmix_client.overlay_on(num)
    elif action == "off":
        success = vmix_client.overlay_off(num)
    else:
        raise HTTPException(status_code=400, detail="Action must be 'on' or 'off'")
    return {"status": "ok", "command": f"overlay/{num}/{action}", "success": success}


@app.post("/api/vmix/recording/{action}")
async def api_recording(action: str):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    
    if action == "start":
        success = vmix_client.recording_start()
    elif action == "stop":
        success = vmix_client.recording_stop()
    elif action == "toggle":
        success = vmix_client.recording_toggle()
    else:
        raise HTTPException(status_code=400, detail="Action must be 'start', 'stop', or 'toggle'")
    return {"status": "ok", "command": f"recording/{action}", "success": success}


# ============ Audio Controls ============

@app.post("/api/vmix/volume")
async def api_volume(volume_data: VolumeControl):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.set_volume(volume_data.input_id, volume_data.volume)
    return {"status": "ok", "command": "set_volume", "success": success}


@app.post("/api/vmix/mute/{input_id}")
async def api_mute(input_id: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.mute(input_id)
    return {"status": "ok", "command": f"mute/{input_id}", "success": success}


@app.post("/api/vmix/unmute/{input_id}")
async def api_unmute(input_id: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.unmute(input_id)
    return {"status": "ok", "command": f"unmute/{input_id}", "success": success}


@app.post("/api/vmix/audio/toggle")
async def api_audio_toggle(input: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.send_command(f"Audio Input={input}")
    return {"status": "ok", "success": success}


# ============ Streaming Controls ============

@app.post("/api/vmix/streaming/start")
async def api_stream_start():
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.send_command("StartStream")
    return {"status": "ok", "success": success}


@app.post("/api/vmix/streaming/stop")
async def api_stream_stop():
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.send_command("StopStream")
    return {"status": "ok", "success": success}


# ============ Specific Input Controls ============

@app.post("/api/vmix/quickplay")
async def api_quickplay_input(input: int = 0):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    if input == 0:
        success = vmix_client.send_command("QuickPlay")
    else:
        success = vmix_client.quickplay_input(input)
    return {"status": "ok", "command": f"quickplay input={input}", "success": success}


@app.post("/api/vmix/cut")
async def api_cut_input(input: int = 0):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    if input == 0:
        success = vmix_client.send_command("Cut")
    else:
        success = vmix_client.cut_input(input)
    return {"status": "ok", "command": f"cut input={input}", "success": success}


@app.post("/api/vmix/loop")
async def api_loop_input(input: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.loop_input(input)
    return {"status": "ok", "command": f"loop input={input}", "success": success}


@app.post("/api/vmix/playpause")
async def api_playpause_input(input: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    success = vmix_client.playpause_input(input)
    return {"status": "ok", "command": f"playpause input={input}", "success": success}


@app.post("/api/vmix/overlay/{overlay_num}")
async def api_overlay_input(overlay_num: int, input: int):
    if not vmix_client:
        raise HTTPException(status_code=503, detail="vMix client not initialized")
    if overlay_num < 1 or overlay_num > 4:
        raise HTTPException(status_code=400, detail="Overlay number must be 1-4")
    success = vmix_client.overlay_input(overlay_num, input)
    return {"status": "ok", "command": f"overlay{overlay_num} input={input}", "success": success}


# ============ Detailed Status & Extras ============

@app.get("/api/status/detailed")
async def get_detailed_status():
    if not vmix_client:
        return {"connected": False, "error": "Client not initialized"}
    try:
        status = vmix_client.request_status()
        overlays = vmix_client.get_overlays() if vmix_client else {}
        if hasattr(vmix_client, '_last_xml_root') and vmix_client._last_xml_root:
            for ov in vmix_client._last_xml_root.findall('.//overlay'):
                num = ov.get('number', '')
                input_on = ov.get('input', '')
                if input_on and input_on != '0':
                    overlays[num] = input_on
        
        return {
            "connected": vmix_client.connected if hasattr(vmix_client, 'connected') else False,
            "vmix_ip": config.get("vmix_ip", ""),
            "vmix_port": config.get("vmix_port", 8099),
            "program": status.get('program', ''),
            "program_number": status.get('program_number', ''),
            "preview": status.get('preview', ''),
            "preview_number": status.get('preview_number', ''),
            "recording": status.get('recording', False),
            "ftb": status.get('ftb', False),
            "inputs": status.get('inputs', []),
            "overlays": overlays
        }
    except Exception as e:
        logger.error(f"Error getting detailed status: {e}")
        return {"connected": False, "error": str(e)}


# ============ WebSocket Endpoint (Clean Architecture) ============

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    websocket_connections.append(websocket)
    logger.info("🟢 หน้าเว็บเชื่อมต่อท่อส่งสัญญาณ WebSocket สำเร็จ")
    
    try:
        await websocket.send_json({
            "type": "connection_status",
            "connected": vmix_client.connected if vmix_client else False,
            "host": config["vmix_ip"],
            "port": config["vmix_port"]
        })
    except Exception as e:
        logger.error(f"ไม่สามารถส่งสถานะเริ่มต้นได้: {e}")
        if websocket in websocket_connections:
            websocket_connections.remove(websocket)
        return

    try:
        import asyncio
        while True:
            await asyncio.sleep(10)
            await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        if websocket in websocket_connections:
            websocket_connections.remove(websocket)
        logger.info("🔴 หน้าเว็บปิดการเชื่อมต่อ WebSocket (Disconnect)")
    except Exception as e:
        logger.error(f"ท่อส่งสัญญาณเกิดข้อผิดพลาด: {e}")
        if websocket in websocket_connections:
            websocket_connections.remove(websocket)


# ============ Internal Bridge API ============

# =====================================================================
# ⚡ รหัสควบคุมช่องสัญญานแบบไร้แรงต้าน (Zero-Resistance Queue Engine)
# =====================================================================
import asyncio
from fastapi import BackgroundTasks

# 📦 ท่อพักคิวข้อมูลความเร็วสูงระดับ RAM สำหรับแชร์สัญญาณบลูทูธ
smc_queue = asyncio.Queue()

async def smc_queue_worker():
    """โปรแกรมทำงานเบื้องหลัง คอยดึงคิวข้อมูลพ่นส่งออกไปหน้าบ้านแบบไม่แย่ง Thread หลัก"""
    while True:
        payload = await smc_queue.get()
        if not websocket_connections:
            smc_queue.task_done()
            continue
            
        # 🎯 คืนค่าหัวข้อกลับเป็นตัวขีดล่าง เพื่อปลุกให้ Fader และ Knob กลับมาทำงานสมูทตามเดิมครับน้าต้อม
        message = {
            "type": "smc_midi",  # ✨ คืนค่ากลับมาเป็นเครื่องหมายขีดล่างดั้งเดิมของน้าต้อมครับ
            "control_type": payload.get("control_type"),
            "channel": payload.get("channel"),
            "midi_value": payload.get("midi_value"),
            "value_percent": payload.get("value_percent"),
            "button_type": payload.get("button_type"),
            "is_pressed": payload.get("is_pressed")
        }
        
        # ยิงกระจายสัญญานออกท่อ WebSocket หน้าบ้านทันที
        for ws in list(websocket_connections):
            try:
                await ws.send_json(message)
            except Exception:
                if ws in websocket_connections:
                    websocket_connections.remove(ws)
                    
        smc_queue.task_done()

# สั่งให้คิววอร์กเกอร์เริ่มตื่นขึ้นมาแอบทำงานเงียบๆ เบื้องหลังทันทีที่รันระบบ
@app.on_event("startup")
async def startup_event():
    asyncio.create_task(smc_queue_worker())

@app.post("/api/internals/smc-midi")
async def receive_internal_smc_midi(data: SMCMidiData):
    """จุดรับสัญญานความเร็วแสง (Fire-and-Forget Fast Track)"""
    # โยนแพ็กเก็ตดิบลงถังพักคิวทันทีโดยไม่เสียเวลาประมวลผล
    smc_queue.put_nowait({
        "control_type": data.control_type,
        "channel": data.channel,
        "midi_value": data.midi_value,
        "value_percent": data.value_percent,
        "button_type": data.button_type,
        "is_pressed": data.is_pressed
    })
    
    # รีบสะบัดบิตตอบกลับ 200 OK ให้สายยิงทันทีภายในเวลา 0.001 วินาที เพื่อล้างคอขวด
    return {"status": "queued"}


# ============ Debug / Test Endpoints ============
@app.post("/api/internals/simulate-disconnect")
async def simulate_disconnect():
    """Force disconnect the VMix client for testing purposes"""
    if vmix_client:
        try:
            vmix_client.disconnect()
            return {"status": "ok", "message": "simulated disconnect"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "vmix client not initialized"}


@app.post("/api/internals/simulate-connect")
async def simulate_connect():
    """Force connect the VMix client for testing purposes"""
    if vmix_client:
        try:
            success = vmix_client.connect()
            return {"status": "ok", "connected": success}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "vmix client not initialized"}


@app.get("/api/internals/connection-info")
async def connection_info():
    """Return internal vmix_client connection/debug info"""
    info = {"vmix_client_initialized": vmix_client is not None}
    if not vmix_client:
        return info

    sock = getattr(vmix_client, 'socket', None)
    info.update({
        "connected": getattr(vmix_client, 'connected', False),
        "socket_present": bool(sock),
        "socket_fileno": sock.fileno() if sock else None,
        "heartbeat_interval": getattr(vmix_client, 'heartbeat_interval', None),
        "last_xml_present": bool(getattr(vmix_client, '_last_xml_root', None))
    })
    return info

# ============ Entry Point ============

if __name__ == "__main__":
    import uvicorn
    load_config()
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=config["web_port"],
        reload=False
    )