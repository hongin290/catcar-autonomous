import Foundation
import IOKit
import IOKit.hid

final class T98HIDReader {
    private let manager: IOHIDManager
    private var device: IOHIDDevice?
    private var deviceName: String = "Not Connected"

    private var steerRaw: Int = 32768
    private var axisY: Int = 65535
    private var axisRz: Int = 65535
    private var axisSlider: Int = 65535
    private var povRaw: Int = 8
    private var buttonStates: [Int: Bool] = [:]

    init() {
        manager = IOHIDManagerCreate(kCFAllocatorDefault, IOOptionBits(kIOHIDOptionsTypeNone))
        let matches: [[String: Any]] = [
            // Exact match: Thrustmaster T98 Ferrari 296 GTB
            [
                kIOHIDVendorIDKey as String: 0x044F,
                kIOHIDProductIDKey as String: 0xB697,
            ],
            // Fallback: any USB Joystick or Gamepad
            [
                kIOHIDDeviceUsagePageKey as String: kHIDPage_GenericDesktop,
                kIOHIDDeviceUsageKey as String: kHIDUsage_GD_Joystick,
            ],
            [
                kIOHIDDeviceUsagePageKey as String: kHIDPage_GenericDesktop,
                kIOHIDDeviceUsageKey as String: kHIDUsage_GD_GamePad,
            ],
        ]
        IOHIDManagerSetDeviceMatchingMultiple(manager, matches as CFArray)

        let ctx = Unmanaged.passUnretained(self).toOpaque()
        IOHIDManagerRegisterDeviceMatchingCallback(manager, { context, _, _, dev in
            guard let context = context else { return }
            let reader = Unmanaged<T98HIDReader>.fromOpaque(context).takeUnretainedValue()
            reader.onDeviceConnected(dev)
        }, ctx)

        IOHIDManagerRegisterDeviceRemovalCallback(manager, { context, _, _, dev in
            guard let context = context else { return }
            let reader = Unmanaged<T98HIDReader>.fromOpaque(context).takeUnretainedValue()
            reader.onDeviceRemoved(dev)
        }, ctx)

        IOHIDManagerRegisterInputValueCallback(manager, { context, _, _, value in
            guard let context = context else { return }
            let reader = Unmanaged<T98HIDReader>.fromOpaque(context).takeUnretainedValue()
            reader.onInputValue(value)
        }, ctx)

        IOHIDManagerScheduleWithRunLoop(manager, CFRunLoopGetMain(), CFRunLoopMode.defaultMode.rawValue)
        IOHIDManagerOpen(manager, IOOptionBits(kIOHIDOptionsTypeNone))
    }

    private func onDeviceConnected(_ dev: IOHIDDevice) {
        let name = IOHIDDeviceGetProperty(dev, kIOHIDProductKey as CFString) as? String ?? "HID Wheel"
        // Prefer Thrustmaster / T98 if multiple controllers exist
        if device == nil || name.lowercased().contains("t98") || name.lowercased().contains("thrustmaster") {
            device = dev
            deviceName = name
            readInitialValues(dev)
        }
    }

    private func onDeviceRemoved(_ dev: IOHIDDevice) {
        if let cur = device, CFEqual(cur, dev) {
            device = nil
            deviceName = "Not Connected"
            steerRaw = 32768
            axisY = 65535
            axisRz = 65535
            axisSlider = 65535
            povRaw = 8
            buttonStates.removeAll()
        }
    }

    private func readInitialValues(_ dev: IOHIDDevice) {
        guard let elems = IOHIDDeviceCopyMatchingElements(dev, nil, IOOptionBits(kIOHIDOptionsTypeNone)) as? [IOHIDElement] else {
            return
        }
        let ptr = UnsafeMutablePointer<Unmanaged<IOHIDValue>>.allocate(capacity: 1)
        defer { ptr.deallocate() }
        for e in elems {
            if IOHIDDeviceGetValue(dev, e, ptr) == kIOReturnSuccess {
                let val = ptr.pointee.takeUnretainedValue()
                applyElementValue(e, raw: IOHIDValueGetIntegerValue(val))
            }
        }
    }

    private func onInputValue(_ value: IOHIDValue) {
        let elem = IOHIDValueGetElement(value)
        if let cur = device {
            let srcDev = IOHIDElementGetDevice(elem)
            if !CFEqual(cur, srcDev) { return }
        }
        applyElementValue(elem, raw: IOHIDValueGetIntegerValue(value))
    }

    private func normalizeToU16(_ raw: Int, minVal: Int, maxVal: Int) -> Int {
        if maxVal <= minVal { return 0 }
        let clamped = max(minVal, min(maxVal, raw))
        return Int(round(Double(clamped - minVal) * 65535.0 / Double(maxVal - minVal)))
    }

    private func applyElementValue(_ elem: IOHIDElement, raw: Int) {
        let page = Int(IOHIDElementGetUsagePage(elem))
        let usage = Int(IOHIDElementGetUsage(elem))
        let lmin = IOHIDElementGetLogicalMin(elem)
        let lmax = IOHIDElementGetLogicalMax(elem)

        if page == kHIDPage_Button && usage >= 1 && usage <= 13 {
            buttonStates[usage] = (raw != 0)
        } else if page == kHIDPage_GenericDesktop {
            switch usage {
            case kHIDUsage_GD_X:        // 0x30 Steering
                steerRaw = normalizeToU16(raw, minVal: lmin, maxVal: lmax)
            case kHIDUsage_GD_Y:        // 0x31 Brake / Pedal Y
                axisY = normalizeToU16(raw, minVal: lmin, maxVal: lmax)
            case kHIDUsage_GD_Rz:       // 0x35 Accelerator (Gas)
                axisRz = normalizeToU16(raw, minVal: lmin, maxVal: lmax)
            case kHIDUsage_GD_Slider:   // 0x36 Brake / Slider
                axisSlider = normalizeToU16(raw, minVal: lmin, maxVal: lmax)
            case kHIDUsage_GD_Hatswitch: // 0x39 POV
                povRaw = raw
            default:
                break
            }
        }
    }

    func emitJSON() {
        let connected = (device != nil)
        var mask = 0
        var pressed: [Int] = []
        if connected {
            for b in 1...13 {
                if buttonStates[b] == true {
                    mask |= (1 << (b - 1))
                    pressed.append(b)
                }
            }
        }

        // T98 pedals rest at 65535 and go to 0 when fully pressed -> invert to 0..65535
        let accel = connected ? max(0, min(65535, 65535 - axisRz)) : 0
        let brakeY = connected ? max(0, min(65535, 65535 - axisY)) : 0
        let brakeS = connected ? max(0, min(65535, 65535 - axisSlider)) : 0
        let brake = max(brakeY, brakeS)

        let pov = (connected && povRaw >= 0 && povRaw <= 7) ? (povRaw * 4500) : 65535
        let safeName = deviceName.replacingOccurrences(of: "\"", with: "")
        let pressedStr = pressed.map(String.init).joined(separator: ",")

        let line = "{\"connected\":\(connected ? "true" : "false"),\"name\":\"\(safeName)\",\"steer\":\(connected ? steerRaw : 32768),\"brake\":\(brake),\"accel\":\(accel),\"buttons\":\(mask),\"pov\":\(pov),\"pressed\":[\(pressedStr)]}\n"
        if let data = line.data(using: .utf8) {
            FileHandle.standardOutput.write(data)
        }
    }
}

let reader = T98HIDReader()
let timer = Timer.scheduledTimer(withTimeInterval: 0.02, repeats: true) { _ in
    reader.emitJSON()
}
RunLoop.main.add(timer, forMode: .default)
CFRunLoopRun()
