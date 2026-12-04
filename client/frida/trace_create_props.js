/**
 * READ-ONLY RE trace: log each property that EntityType::newDictionary reads for a createEntity.
 *   0x9a4cdc  DataDescription::createFromStream(this = DataDescription*, stream, ...)
 *   0x9a5008  DataDescription name getter -> libc++ std::string*
 * Prints "CPROP <n> <name> <bytes remaining>" in the order the client parses a non-player create.
 * The last line printed before a crash is where the server stream and the client list diverge.
 * Observes only; it calls the name getter and the stream's size() virtual (same as trace_prop_order.js).
 */
const lib = Process.findModuleByName("libclient.so");
const getName = new NativeFunction(lib.base.add(0x9a5008), "pointer", ["pointer"]);
function readStdString(p) {
    const b0 = p.readU8();
    if ((b0 & 1) === 0) return p.add(1).readUtf8String(b0 >> 1);
    const n = p.add(8).readU64().toNumber();
    return p.add(16).readPointer().readUtf8String(n);
}
let n = 0;
Interceptor.attach(lib.base.add(0x9a4cdc), {
    onEnter(args) {
        let name = "?", size = -1;
        try { name = readStdString(getName(args[0])); } catch (e) { name = "err:" + e; }
        try {
            const stream = args[1];
            size = new NativeFunction(stream.readPointer().add(0x18).readPointer(), "int", ["pointer"])(stream);
        } catch (e) { size = -2; }
        console.log("CPROP " + (n++) + " " + name + " " + size);
    }
});
console.log("[+] create-prop hook ready");
