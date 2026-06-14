"""
vMix TCP Client Module - Complete Working Version
"""

import socket
import threading
import time
import logging
import xml.etree.ElementTree as ET
from typing import Optional, Dict, Any, Callable

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class VMixClient:
    def __init__(self, host: str, port: int, on_status_change: Callable = None, heartbeat_interval: int = 2):
        self.host = host
        self.port = port
        self.heartbeat_interval = heartbeat_interval
        self.socket: Optional[socket.socket] = None
        self.connected = False
        self.on_status_change = on_status_change
        self._stop_heartbeat = threading.Event()
        self._heartbeat_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._status_cache = {
            "program": "",
            "program_number": "",
            "preview": "",
            "preview_number": "",
            "recording": False,
            "ftb": False,
            "inputs": []
        }
        self._last_xml_root = None
        
    def connect(self) -> bool:
        """Establish TCP connection to vMix"""
        try:
            with self._lock:
                if self.socket:
                    self.disconnect()
                
                self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.socket.settimeout(3)
                # เปิด Keep Alive
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                
                self.socket.connect((self.host, self.port))
                self.connected = True
                logger.info(f"Connected to vMix at {self.host}:{self.port}")
                
                self._start_heartbeat()
                
                if self.on_status_change:
                    self.on_status_change(True, self.host, self.port)
                
                return True
                
        except Exception as e:
            logger.error(f"Failed to connect to vMix: {e}")
            self.connected = False
            if self.on_status_change:
                self.on_status_change(False, self.host, self.port)
            return False

    def disconnect(self):
        """Close TCP connection"""
        self._stop_heartbeat.set()
        if self._heartbeat_thread and self._heartbeat_thread is not threading.current_thread():
            self._heartbeat_thread.join(timeout=2)
        
        with self._lock:
            if self.socket:
                try:
                    self.socket.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    self.socket.close()
                except Exception:
                    pass
                self.socket = None
        self.connected = False
        logger.info("Disconnected from vMix")
        
        if self.on_status_change:
            self.on_status_change(False, self.host, self.port)

    def send_command(self, command: str) -> bool:
        """Send a command to vMix"""
        if not self.connected:
            logger.warning(f"Cannot send command '{command}': not connected")
            return False
        
        try:
            with self._lock:
                if self.socket:
                    if not command.startswith("FUNCTION "):
                        command = f"FUNCTION {command}"
                    if not command.endswith('\r\n'):
                        command = command + '\r\n'
                    self.socket.send(command.encode())
                    logger.info(f"Sent: {command.strip()}")
                    return True
        except Exception as e:
            logger.error(f"Error sending command '{command}': {e}")
            self.connected = False
            return False
        
        return False
    def _check_connection(self):
        """Check if connection is still alive"""
        if self.connected and self.socket:
            try:
                self.socket.send(b'\r\n')
                return True
            except:
                self.connected = False
                return False
        return False    

    def request_status(self) -> Dict[str, Any]:
        """Request XML status with auto-reconnect"""
        if not self.connected:
            logger.warning("Not connected, attempting reconnect...")
            self.connect()
            if not self.connected:
                return self._status_cache
        
        try:
            with self._lock:
                if self.socket:
                    self.socket.send(b'XML\r\n')
                    time.sleep(0.1)
                    
                    data = b''
                    self.socket.settimeout(2)
                    while True:
                        try:
                            chunk = self.socket.recv(8192)
                            if not chunk:
                                break
                            data += chunk
                            if b'</vmix>' in chunk:
                                break
                        except socket.timeout:
                            break
                    self.socket.settimeout(5)
                    
                    raw = data.decode('utf-8', errors='ignore')
                    
                    if raw.startswith('XML '):
                        xml_start = raw.find('<vmix>')
                        if xml_start > 0:
                            raw = raw[xml_start:]
                    
                    if '<vmix>' in raw:
                        xml_start = raw.find('<vmix>')
                        xml_end = raw.find('</vmix>') + 7
                        xml_str = raw[xml_start:xml_end]
                        return self._parse_status(xml_str)
                    
                    return self._status_cache
                    
        except Exception as e:
            logger.error(f"Error requesting status: {e}")
            self.connected = False
            # do not reconnect here immediately from a status request thread;
            # heartbeat or caller can re-establish later to avoid thread re-entry
        return self._status_cache

    def _parse_status(self, xml_data: str) -> Dict[str, Any]:
        """Parse vMix XML status"""
        try:
            root = ET.fromstring(xml_data)
            self._last_xml_root = root            
            active = root.findtext('active', '')
            preview = root.findtext('preview', '')
            recording = root.findtext('recording', 'False') == 'True'
            ftb = root.findtext('fadeToBlack', 'False') == 'True'
            
            inputs = []
            for inp in root.findall('.//input'):
                inputs.append({
                    'number': inp.get('number', ''),
                    'title': inp.get('title', ''),
                    'shortTitle': inp.get('shortTitle', ''),
                    'state': inp.get('state', ''),
                    'muted': inp.get('muted', 'False') == 'True',
                    'volume': int(inp.get('volume', '100')) if inp.get('volume') else None,
                    'type': inp.get('type', ''),
                    'loop': inp.get('loop', 'False')    
                })
            
            program_title = ''
            preview_title = ''
            for inp in inputs:
                if str(inp['number']) == str(active):
                    program_title = inp.get('shortTitle') or inp.get('title', '')
                if str(inp['number']) == str(preview):
                    preview_title = inp.get('shortTitle') or inp.get('title', '')
            
            self._status_cache = {
                'program': program_title if program_title else f"Input {active}",
                'program_number': active,
                'preview': preview_title if preview_title else f"Input {preview}",
                'preview_number': preview,
                'recording': recording,
                'ftb': ftb,
                'inputs': inputs
            }
            self._last_xml_root = root
            logger.info(f"Status: PGM={self._status_cache['program']}, PVW={self._status_cache['preview']}")
            return self._status_cache
            
        except Exception as e:
            logger.error(f"Failed to parse XML: {e}")
            return self._status_cache

    def _send_heartbeat(self):
        """Send heartbeat"""
        if not self.connected:
            return

        try:
            with self._lock:
                if not self.socket:
                    raise OSError("no socket")

                # send a short heartbeat
                try:
                    self.socket.send(b'\r\n')
                except (BrokenPipeError, OSError) as e:
                    raise

                # quickly check if the peer closed the connection
                try:
                    import select
                    r, _, _ = select.select([self.socket], [], [], 0)
                    if r:
                        data = self.socket.recv(1024)
                        if data == b'':
                            # remote closed
                            raise OSError('remote closed')
                except Exception:
                    # Non-fatal: we'll treat as closed below
                    raise

        except (socket.error, BrokenPipeError, OSError) as e:
            logger.warning(f"Heartbeat detected disconnect: {e}")
            self.connected = False
            try:
                with self._lock:
                    if self.socket:
                        try:
                            self.socket.shutdown(socket.SHUT_RDWR)
                        except Exception:
                            pass
                        try:
                            self.socket.close()
                        except Exception:
                            pass
                        self.socket = None
            except Exception:
                pass

            if self.on_status_change:
                try:
                    self.on_status_change(False, self.host, self.port)
                except Exception:
                    pass

    def _start_heartbeat(self):
        """Start heartbeat thread"""
        self._stop_heartbeat.clear()
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()

    def _heartbeat_loop(self):
        """Heartbeat loop ประสิทธิภาพสูง (v2.0 Non-blocking Lean Mode)"""
        while not self._stop_heartbeat.is_set():
            time.sleep(self.heartbeat_interval)
        
            if not self.connected:
                logger.warning("Not connected, attempting reconnect...")
                self.connect()
            else:
                # 🟢 ทำหน้าที่แค่ยิงเช็คชีพจรสายสั้นๆ ส่ง b'\r\n' เท่านั้น
                self._send_heartbeat()
                
                # 🔒 ⚡ ปลดล็อกถอดคำสั่ง self.request_status() ออกจากตรงนี้เด็ดขาด!
                # เพื่อป้องกันไม่ให้ข้อมูล XML ก้อนใหญ่ไปบล็อกคิวสัญญาน Fader ของ SMC Mixer ครับ

    # Commands
    def get_overlays(self) -> dict:
        """Get current overlay status from XML text node"""
        overlays = {}
        if self._last_xml_root:
            for ov in self._last_xml_root.findall('.//overlay'):
                num = ov.get('number', '')
                # text node คือ input number (เช่น <overlay number="1">1</overlay>)
                input_on = ov.text.strip() if ov.text and ov.text.strip() else ''
                if input_on and input_on != '0':
                    overlays[num] = input_on
                    logger.info(f"Overlay {num} -> Input {input_on}")
                else:
                    logger.debug(f"Overlay {num} is empty")
        return overlays
    
    def cut(self) -> bool:
        return self.send_command("Cut")

    def transition(self, effect: str) -> bool:
        return self.send_command(effect.capitalize())

    def ftb_on(self) -> bool:
        return self.send_command("FadeToBlack On")

    def ftb_off(self) -> bool:
        return self.send_command("FadeToBlack Off")

    def ftb_toggle(self) -> bool:
        return self.send_command("FadeToBlack")
        
    def quickplay(self) -> bool:
        return self.send_command("QuickPlay")

    def recording_start(self) -> bool:
        return self.send_command("StartRecording")

    def recording_stop(self) -> bool:
        return self.send_command("StopRecording")

    def recording_toggle(self) -> bool:
        return self.send_command("StartStopRecording")

    # ใน vmix_client.py เพิ่ม/แก้ไข:
    def overlay_on(self, overlay_num: int) -> bool:
        """Turn on overlay"""
        return self.send_command(f"OverlayInput{overlay_num} On")

    def overlay_off(self, overlay_num: int) -> bool:
        """Turn off overlay"""
        return self.send_command(f"OverlayInput{overlay_num} Off")

    def set_volume(self, input_id: int, volume: int) -> bool:
        return self.send_command(f"SetVolume {input_id} {volume}")

    def play(self) -> bool:
        """Play"""
        return self.send_command("Play")

    def pause(self) -> bool:    
        """Pause"""
        return self.send_command("Pause")

    def stop(self) -> bool:
        """Stop"""
        return self.send_command("Stop")
    # เพิ่มฟังก์ชันเหล่านี้ใน class VMixClient

    def quickplay_input(self, input_num: int) -> bool:
        """QuickPlay to specific input"""
        return self.send_command(f"QuickPlay Input={input_num}")

    def cut_input(self, input_num: int) -> bool:
        """Cut to specific input"""
        return self.send_command(f"Cut Input={input_num}")

    def loop_input(self, input_num: int) -> bool:   
        """Toggle Loop on specific input"""
        return self.send_command(f"Loop Input={input_num}")

    def playpause_input(self, input_num: int) -> bool:
        """Play/Pause specific input"""
        return self.send_command(f"PlayPause Input={input_num}")

    def overlay_input(self, overlay_num: int, input_num: int) -> bool:
        """Send input to specific overlay"""
        return self.send_command(f"OverlayInput{overlay_num} Input={input_num}")

    def audio_toggle_input(self, input_num: int) -> bool:
        """Toggle Mute/Unmute on specific input"""
        # First get current mute status from cache
        current_muted = False
        for inp in self._status_cache.get('inputs', []):
            if str(inp.get('number')) == str(input_num):
                current_muted = inp.get('muted', False)
                break
    
        if current_muted:
            return self.send_command(f"Unmute Input={input_num}")
        else:
            return self.send_command(f"Mute Input={input_num}")

    def play_program(self) -> bool:   
        """Play Program (Input -1)"""
        return self.send_command("Play Input=-1")

    def pause_program(self) -> bool:
        """Pause Program (Input -1)"""
        return self.send_command("Pause Input=-1")

    def restart_program(self) -> bool:
        """Restart Program (Input -1)"""
        return self.send_command("Restart Input=-1")
    def audio_toggle(self, input_num: int) -> bool:
        """Toggle Mute/Unmute on specific input"""
        return self.send_command(f"Audio Input={input_num}")
        
        