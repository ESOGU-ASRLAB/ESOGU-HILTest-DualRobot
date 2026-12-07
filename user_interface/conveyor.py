"""Real conveyor control through the UR10e control box (Free Move tab).

Measured 30 Nov 2026 with find_io_pins.py (pymoveit2_real/docs/UR_DIGITAL_IO.md):
    standard_digital_out[2]  inverter_fw_cv: forward enable, must be 1 to move
    analog_out[0]            speed reference, 0-10 V

Units differ by direction: the analog command is a 0..1 FRACTION (the UR client
library rejects anything else) while io_states reports VOLTS (or AMPS, see domain).

AO0 is written with set_analog_output, NOT set_io: set_io carries no domain, and on
this robot it switched AO0 to CURRENT (seen 30 Nov 2026). A current reading of
0.004 looks like "0 V", so every analog confirmation also requires the domain.

SetIO's `success` is not trusted: on timeout gpio_controller.cpp casts its
"waiting" marker (2.0) to true. Every command is confirmed on io_states instead.
That proves the state of the outputs, not that the belt is physically turning.
"""
import math
import os
import threading
import time

IO_STATES = "/io_and_status_controller/io_states"
SET_IO = "/io_and_status_controller/set_io"
SET_ANALOG = "/io_and_status_controller/set_analog_output"
DOUT_FORWARD = 2
AOUT_SPEED = 0
FULL_SCALE_V = 10.0
MAX_V = min(FULL_SCALE_V, float(os.environ.get("CONVEYOR_MAX_V", "10")))
DOMAIN_VOLTAGE = 1
STALE_S = 1.0            # io_states older than this = unknown
TOL_V = 0.15
ZERO_V = 0.1


class ConveyorError(Exception):
    pass


class _Superseded(ConveyorError):
    pass


class _Link:
    """Node + executor in a private rclpy context."""

    def __init__(self, name):
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from rclpy.qos import qos_profile_system_default
        from ur_msgs.msg import IOStates
        from ur_msgs.srv import SetAnalogOutput, SetIO
        import rclpy
        self.SetIO = SetIO
        self.SetAnalogOutput = SetAnalogOutput
        self.context = Context()
        rclpy.init(context=self.context,
                   signal_handler_options=rclpy.SignalHandlerOptions.NO)
        self.node = Node(name, context=self.context)
        self.client = self.node.create_client(SetIO, SET_IO)
        self.analog_client = self.node.create_client(SetAnalogOutput, SET_ANALOG)
        self.lock = threading.Lock()
        self.sample = None             # (monotonic time, enabled, volts, domain)
        self.node.create_subscription(IOStates, IO_STATES, self._cb,
                                      qos_profile_system_default)
        self.executor = SingleThreadedExecutor(context=self.context)
        self.executor.add_node(self.node)
        self.running = True
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()

    def _cb(self, msg):
        d = next((x for x in msg.digital_out_states if x.pin == DOUT_FORWARD), None)
        a = next((x for x in msg.analog_out_states if x.pin == AOUT_SPEED), None)
        if d is not None and a is not None:
            with self.lock:
                self.sample = (time.monotonic(), bool(d.state), float(a.state),
                               int(a.domain))

    def _spin(self):
        while self.running and self.context.ok():
            try:
                self.executor.spin_once(timeout_sec=0.1)
            except Exception as e:
                if self.running and self.context.ok():
                    print(f"[Conveyor] spin error: {e}")
                    time.sleep(0.1)

    def fresh(self):
        with self.lock:
            s = self.sample
        return s if s and time.monotonic() - s[0] < STALE_S else None

    @staticmethod
    def _call(client, req, timeout=2.0):
        """Send one request. The reply only tells us it was handled."""
        done = threading.Event()
        future = client.call_async(req)
        future.add_done_callback(lambda _f: done.set())
        if not done.wait(timeout):
            client.remove_pending_request(future)
            raise ConveyorError(f"{client.srv_name} did not answer")

    def digital(self, on):
        req = self.SetIO.Request()
        req.fun, req.pin = self.SetIO.Request.FUN_SET_DIGITAL_OUT, DOUT_FORWARD
        req.state = 1.0 if on else 0.0
        self._call(self.client, req)

    def volts(self, v, check=None):
        """Set AO0 in the VOLTAGE domain and confirm value AND domain.

        Retried: setAnalogOutput() writes the value before the domain, so the
        control loop can consume the value alone and send it without a domain.
        """
        req = self.SetAnalogOutput.Request()
        req.data.pin, req.data.domain = AOUT_SPEED, DOMAIN_VOLTAGE
        req.data.state = v / FULL_SCALE_V
        tol = ZERO_V if v == 0 else TOL_V
        for attempt in range(3):
            if check:
                check()
            self._call(self.analog_client, req)
            try:
                return self.confirm(
                    lambda s: s[3] == DOMAIN_VOLTAGE and abs(s[2] - v) <= tol,
                    f"{v:.2f} V", timeout=0.5, check=check)
            except _Superseded:
                raise
            except ConveyorError:
                if attempt == 2:
                    s = self.fresh()
                    if s and s[3] != DOMAIN_VOLTAGE:
                        raise ConveyorError("AO0 stays in CURRENT mode")
                    raise

    def confirm(self, predicate, what, timeout=1.5, check=None):
        sent = time.monotonic()
        while time.monotonic() - sent < timeout:
            if check:
                check()
            s = self.fresh()
            # A sample from before the command must not confirm it.
            if s and s[0] > sent and predicate(s):
                return
            time.sleep(0.02)
        raise ConveyorError(f"{what} not confirmed on io_states")

    def close(self):
        self.running = False
        self.thread.join(timeout=2.0)
        try:
            self.node.destroy_node()
            self.context.try_shutdown()
        except Exception:
            pass


class Conveyor:
    def __init__(self):
        self._link = None
        self._lock = threading.Lock()         # one command sequence at a time
        self._gen_lock = threading.Lock()
        self._generation = 0                  # bumped by stop(): aborts a running start/speed
        self._may_run = False                 # we energised it and have not confirmed a stop
        self._wanted = 0.0                    # newest slider value
        self._busy = ""
        self._error = ""
        self._emit = lambda event, data: None
        self._log = lambda message: None
        self._is_fake = lambda: False
        self._running = False

    def start_node(self, emit, log, is_fake):
        self._emit, self._log, self._is_fake = emit, log, is_fake
        try:
            self._link = _Link("dashboard_conveyor")
        except Exception as e:
            self._error = f"ROS2 unavailable: {e}"
            print(f"[Conveyor] disabled: {e}")
        self._running = True
        threading.Thread(target=self._push, daemon=True).start()

    def status(self):
        s = self._link.fresh() if self._link else None
        fake = bool(self._is_fake())
        reason = ""
        if fake:
            reason = "Fake hardware"
        elif s is None:
            reason = "UR driver offline"
        return {
            "available": not reason, "reason": reason,
            # None = unknown: never shown as "stopped".
            "enabled": s[1] if s else None,
            "volts": round(s[2], 2) if s and s[3] == DOMAIN_VOLTAGE else None,
            "domain": ("VOLTAGE" if s[3] == DOMAIN_VOLTAGE else "CURRENT") if s else None,
            "busy": self._busy, "error": self._error, "max_v": MAX_V,
            "may_run": self._may_run,
        }

    def _push(self):
        while self._running:
            try:
                self._emit("conveyor_status", self.status())
            except Exception as e:
                print(f"[Conveyor] push error: {e}")
            time.sleep(0.25)

    @staticmethod
    def _voltage(value):
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ConveyorError("invalid voltage")
        if isinstance(value, bool) or not math.isfinite(v) or not 0.0 <= v <= MAX_V:
            raise ConveyorError(f"voltage must be within 0-{MAX_V:g} V")
        return v

    def _require(self):
        st = self.status()
        if not st["available"]:
            raise ConveyorError(st["reason"])
        return st

    def _command(self, name, body, wait=False):
        with self._gen_lock:
            gen = self._generation

        def check():
            with self._gen_lock:
                if gen != self._generation:
                    raise _Superseded("cancelled by STOP")
        if not self._lock.acquire(blocking=wait):
            self._log(f"⚠️ {name} ignored: another command is in progress.")
            return False
        try:
            self._busy, self._error = name, ""
            check()
            body(check)
            return True
        except _Superseded:
            self._log(f"{name} cancelled by STOP.")
            return False
        except Exception as e:
            self._error = f"{name}: {e}"
            self._log(f"❌ {self._error}")
            return False
        finally:
            self._busy = ""
            self._lock.release()

    def start(self, volts):
        def body(check):
            v = self._voltage(volts)
            st = self._require()
            if st["enabled"]:
                raise ConveyorError("already enabled")
            link = self._link
            # 0 V first: AO0 keeps its last value, so enabling forward over a
            # leftover reference would start the belt at an unrequested speed.
            link.volts(0.0, check)
            check()
            self._may_run = True
            try:
                link.digital(True)
                link.confirm(lambda s: s[1], "DOUT2 on", check=check)
                check()
                link.volts(v, check)
            except _Superseded:
                raise                        # stop() is waiting and will de-energise
            except Exception:
                self._deenergise(link)       # half-started: go back to a safe state
                raise
            self._log(f"▶️ Conveyor forward, {v:.2f} V.")
        return self._command("START", body)

    def set_speed(self, volts):
        # Slider: a newer value waits for the one in flight instead of being
        # dropped, and every waiter sends the NEWEST value. STOP cancels them all.
        try:
            self._wanted = self._voltage(volts)
        except ConveyorError as e:
            self._error = f"SPEED: {e}"
            self._log(f"❌ {self._error}")
            return False

        def body(check):
            v = self._wanted
            if not self._require()["enabled"]:
                raise ConveyorError("conveyor is not running")
            self._may_run = True
            check()
            self._link.volts(v, check)
            self._log(f"Conveyor speed reference {v:.2f} V.")
        return self._command("SPEED", body, wait=True)

    def _deenergise(self, link):
        """0 V and DOUT2 off. Both are attempted even if one fails."""
        errors = []
        for step in (lambda: link.digital(False), lambda: link.volts(0.0)):
            try:
                step()
            except Exception as e:
                errors.append(str(e))
        try:
            link.confirm(lambda s: not s[1] and s[3] == DOMAIN_VOLTAGE and s[2] < ZERO_V,
                         "stop")
        except ConveyorError as e:
            raise ConveyorError("; ".join(errors + [str(e)]))
        self._may_run = False

    def stop(self):
        """Always allowed: no availability or fake-hardware gate."""
        with self._gen_lock:
            self._generation += 1
        with self._lock:
            self._busy = "STOP"
            try:
                if self._link is None:
                    raise ConveyorError("no ROS2 link")
                self._deenergise(self._link)
                self._error = ""
                self._log("⏹️ Conveyor stopped (DOUT2 = 0, AO0 = 0 V confirmed).")
                return True
            except Exception as e:
                self._error = f"STOP NOT CONFIRMED: {e}"
                self._log(f"🚨 {self._error}. Use the pendant or the physical stop!")
                return False
            finally:
                self._busy = ""

    def stop_before_driver_exit(self):
        """Called while the UR driver still lives: its death leaves outputs as they are."""
        with self._gen_lock:
            self._generation += 1            # also cancels a start still in its first step
        with self._lock:
            pass                             # let a cancelled sequence unwind
        s = self._link.fresh() if self._link else None
        if self._may_run or (s and not self._is_fake() and s[1]):
            return self.stop()
        return True

    def shutdown(self):
        """Dashboard exit. Ctrl+C makes rclpy's signal handler shut every live
        context down ASYNCHRONOUSLY: ours can still report ok() here and die
        before the replies arrive. So the stop always goes through a new context,
        created after the old ones have had time to go."""
        self._running = False
        old = self._link
        if old is None:
            return
        s = old.fresh()
        must_stop = self._may_run or (s and not self._is_fake() and s[1])
        with self._gen_lock:
            self._generation += 1
        with self._lock:
            must_stop = must_stop or self._may_run
        self._link = None
        old.close()
        if not must_stop:
            return
        time.sleep(0.5)
        try:
            link = self._link = _Link("dashboard_conveyor_exit")
            end = time.monotonic() + 3.0
            while time.monotonic() < end and not (
                    link.fresh() and link.client.service_is_ready()
                    and link.analog_client.service_is_ready()):
                time.sleep(0.05)
        except Exception as e:
            self._log(f"🚨 Conveyor stop link failed: {e}. Use the physical stop!")
            return
        self.stop()
        link.close()
        self._link = None


conveyor = Conveyor()
