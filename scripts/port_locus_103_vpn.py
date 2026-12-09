from pathlib import Path
p = Path("Locus/Support/LocalDevVPN.swift")
s = p.read_text()
a = s.index("    static var isConnected: Bool")
b = s.index("\n    }", a) + len("\n    }")
s = s[:a] + "    static var isConnected: Bool {\n        let target = TunnelConfig.targetIP\n        if let source = udpRouteSourceAddress(for: target),\n           let name = interfaceName(owning: source),\n           isTunnelInterface(name) {\n            return true\n        }\n        // Older builds assigned `10.7.0.0/24` directly to the utun.\n        return tunnelInterfaceAddresses().contains { address in\n            address == target || sharesPrivatePrefix(address, target)\n        }\n    }" + s[b:]
a = s.rfind("}")
s = s[:a] + "\n" + "    /// UDP `connect` sends nothing. The kernel only picks the source address for the route.\n    private static func udpRouteSourceAddress(for host: String) -> String? {\n        let fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP)\n        guard fd >= 0 else { return nil }\n        defer { close(fd) }\n\n        var remote = sockaddr_in()\n        remote.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)\n        remote.sin_family = sa_family_t(AF_INET)\n        remote.sin_port = in_port_t(9).bigEndian\n        guard inet_pton(AF_INET, host, &remote.sin_addr) == 1 else { return nil }\n\n        let connected = withUnsafePointer(to: &remote) { pointer -> Int32 in\n            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { address in\n                connect(fd, address, socklen_t(MemoryLayout<sockaddr_in>.size))\n            }\n        }\n        guard connected == 0 else { return nil }\n\n        var local = sockaddr_in()\n        var length = socklen_t(MemoryLayout<sockaddr_in>.size)\n        let named = withUnsafeMutablePointer(to: &local) { pointer -> Int32 in\n            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { address in\n                getsockname(fd, address, &length)\n            }\n        }\n        guard named == 0 else { return nil }\n\n        var buffer = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))\n        guard inet_ntop(AF_INET, &local.sin_addr, &buffer, socklen_t(INET_ADDRSTRLEN)) != nil else { return nil }\n        let address = String(cString: buffer)\n        return address == \"0.0.0.0\" ? nil : address\n    }\n\n    private static func interfaceName(owning address: String) -> String? {\n        enumerateIPv4 { name, host in\n            host == address ? name : nil\n        }\n    }\n\n    private static func tunnelInterfaceAddresses() -> [String] {\n        var found: [String] = []\n        enumerateIPv4 { name, host in\n            if isTunnelInterface(name) { found.append(host) }\n            return nil as String?\n        }\n        return found\n    }\n\n    private static func isTunnelInterface(_ name: String) -> Bool {\n        name.hasPrefix(\"utun\") || name.hasPrefix(\"ipsec\") || name.hasPrefix(\"ppp\")\n    }\n\n    private static func sharesPrivatePrefix(_ address: String, _ target: String) -> Bool {\n        let addressParts = address.split(separator: \".\")\n        let targetParts = target.split(separator: \".\")\n        guard addressParts.count == 4, targetParts.count == 4 else { return false }\n        return addressParts[0] == targetParts[0]\n            && addressParts[1] == targetParts[1]\n            && addressParts[2] == targetParts[2]\n    }\n\n    @discardableResult\n    private static func enumerateIPv4<T>(_ body: (String, String) -> T?) -> T? {\n        var ifaddr: UnsafeMutablePointer<ifaddrs>?\n        guard getifaddrs(&ifaddr) == 0, let first = ifaddr else { return nil }\n        defer { freeifaddrs(ifaddr) }\n\n        var pointer: UnsafeMutablePointer<ifaddrs>? = first\n        while let current = pointer {\n            let interface = current.pointee\n            if let address = interface.ifa_addr,\n               address.pointee.sa_family == UInt8(AF_INET),\n               let namePtr = interface.ifa_name {\n                var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))\n                if getnameinfo(\n                    address,\n                    socklen_t(MemoryLayout<sockaddr_in>.size),\n                    &host,\n                    socklen_t(host.count),\n                    nil,\n                    0,\n                    NI_NUMERICHOST\n                ) == 0 {\n                    if let match = body(String(cString: namePtr), String(cString: host)) {\n                        return match\n                    }\n                }\n            }\n            pointer = interface.ifa_next\n        }\n        return nil\n    }\n" + s[a:]
p.write_text(s)
assert "udpRouteSourceAddress(for: target)" in s

# Upstream CIDR normalization.
p = Path("Locus/Engine/DeviceTunnel.swift")
s = p.read_text()
old = "        return stored\n"
assert s.count(old) == 1
s = s.replace(old, '        let host = stored.split(separator: "/").first.map(String.init) ?? stored\n        return host.isEmpty ? defaultIP : host\n', 1)
p.write_text(s)
# Native error code only; never log pairing credentials.
p = Path("Locus/Engine/LocationEngine.swift")
s = p.read_text()
old = "        if let providerError {\n            idevice_error_free(providerError)"
assert s.count(old) == 1
s = s.replace(old, '        if let providerError {\n            NSLog("[DPort] Developer tunnel creation failed; native code: %@", String(describing: providerError.pointee.code))\n            idevice_error_free(providerError)', 1)
p.write_text(s)

# Refresh VPN status in the DPort bottom tray (RootView, not MapHomeView).
# Live action guards still call LocalDevVPN.isConnected at tap time.
p = Path("Locus/Features/Map/RootView.swift")
s = p.read_text()
begin = s.index("struct BottomControlsView: View {")
finish = s.index("\nstruct IconButton: View {", begin)
block = s[begin:finish]
block = block.replace(
    "struct BottomControlsView: View {",
    """struct BottomControlsView: View {
    @State private var dportVPNConnected = LocalDevVPN.isConnected
    @Environment(\.scenePhase) private var dportVPNScenePhase""",
    1,
)
for old, new in [
    (".fill(LocalDevVPN.isConnected ?", ".fill(dportVPNConnected ?"),
    ("Text(LocalDevVPN.isConnected ?", "Text(dportVPNConnected ?"),
    (".opacity(LocalDevVPN.isConnected ?", ".opacity(dportVPNConnected ?"),
    (".disabled(session.isBusy || !LocalDevVPN.isConnected)", ".disabled(session.isBusy || !dportVPNConnected)"),
]:
    assert old in block, "Missing DPort tray VPN display anchor: " + old
    block = block.replace(old, new)

end_of_body = "        .onDisappear { modeNoticeTask?.cancel(); toastTask?.cancel() }"
assert end_of_body in block, "DPort tray body anchor changed"
block = block.replace(
    end_of_body,
    end_of_body + """
        .task(id: dportVPNScenePhase) {
            guard dportVPNScenePhase == .active else { return }
            while !Task.isCancelled {
                dportVPNConnected = LocalDevVPN.isConnected
                do {
                    try await Task.sleep(nanoseconds: 1_000_000_000)
                } catch {
                    return
                }
            }
        }""",
    1,
)
# Do not show a success toast unless teleport actually established spoofing.
old = 'showToast(session.isSpoofing ? "✓ 已更新定位" : "✓ 定位完成")'
assert old in block, "Locate confirmation anchor changed"
block = block.replace(
    old,
    'if session.isSpoofing && session.lastError == nil { showToast("✓ 定位完成") }',
    1,
)
s = s[:begin] + block + s[finish:]
p.write_text(s)
assert "@State private var dportVPNConnected" in s
assert ".task(id: dportVPNScenePhase)" in s

# A successful VPN route check does not prove the developer tunnel handshake works.
p = Path("Locus/Engine/LocationEngine.swift")
s = p.read_text()
old = "無法開啟開發者通道。請確認 LocalDevVPN 已在 Wi‑Fi 上連線。"
assert old in s, "Expected localized tunnel error text missing"
s = s.replace(
    old,
    "無法建立開發者通道（階段 3）。VPN 已連線仍可能發生此錯誤，請確認 RPPairing 與裝置連線。",
    1,
)
p.write_text(s)
