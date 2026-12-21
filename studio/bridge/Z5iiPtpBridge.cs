using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Api = Interop.PortableDeviceApiLib;
using Types = Interop.PortableDeviceTypesLib;

namespace Z5iiPtpBridge
{
    // Clean managed declaration for GetDevices array marshaling (avoids tlbimp ref-string single-item quirk)
    [ComImport, Guid("a1567595-4c2f-4574-a6fa-ecef917b9a40"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IWpdManagerEx
    {
        void GetDevices([In, Out, MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] pPnPDeviceIDs, ref uint pcPnPDeviceIDs);
        void RefreshDeviceList();
        void GetDeviceFriendlyName([MarshalAs(UnmanagedType.LPWStr)] string pszPnPDeviceID, [In, Out, MarshalAs(UnmanagedType.LPArray)] char[] pDeviceFriendlyName, ref uint pcchDeviceFriendlyName);
    }

    static class WpdKeys
    {
        public static readonly Guid CAT_COMMON  = new Guid("f0422a9c-5dc8-4440-b5bd-5df28835658a");
        public static readonly Guid CAT_MTP_EXT = new Guid("4d545058-1a2e-4106-a357-771e0819fc56");
        public static readonly Guid CAT_CLIENT  = new Guid("204d9f0c-2292-4080-9f42-40664e70f859");

        public static Api._tagpropertykey Key(Guid fmt, uint pid)
        {
            return new Api._tagpropertykey { fmtid = fmt, pid = pid };
        }

        // Common command properties
        public static Api._tagpropertykey COMMON_COMMAND_CATEGORY = Key(CAT_COMMON, 1001);
        public static Api._tagpropertykey COMMON_COMMAND_ID       = Key(CAT_COMMON, 1002);
        public static Api._tagpropertykey COMMON_HRESULT          = Key(CAT_COMMON, 1003);

        // Client info properties
        public static Api._tagpropertykey CLIENT_NAME          = Key(CAT_CLIENT, 2);
        public static Api._tagpropertykey CLIENT_MAJOR_VERSION = Key(CAT_CLIENT, 3);
        public static Api._tagpropertykey CLIENT_MINOR_VERSION = Key(CAT_CLIENT, 4);
        public static Api._tagpropertykey CLIENT_REVISION      = Key(CAT_CLIENT, 5);

        // MTP Vendor Extension command IDs (under CAT_MTP_EXT)
        public const uint CMD_GET_SUPPORTED_VENDOR_OPCODES         = 11;
        public const uint CMD_EXECUTE_COMMAND_WITHOUT_DATA_PHASE   = 12;
        public const uint CMD_EXECUTE_COMMAND_WITH_DATA_TO_READ    = 13;
        public const uint CMD_EXECUTE_COMMAND_WITH_DATA_TO_WRITE   = 14;
        public const uint CMD_READ_DATA                            = 15;
        public const uint CMD_WRITE_DATA                           = 16;
        public const uint CMD_END_DATA_TRANSFER                    = 17;
        public const uint CMD_GET_VENDOR_EXTENSION_DESCRIPTION     = 18;

        // MTP Vendor Extension property keys (exact WpdMtpExtensions.h PIDs 1001..1014)
        public static Api._tagpropertykey PROP_OPERATION_CODE             = Key(CAT_MTP_EXT, 1001);
        public static Api._tagpropertykey PROP_OPERATION_PARAMS           = Key(CAT_MTP_EXT, 1002);
        public static Api._tagpropertykey PROP_RESPONSE_CODE              = Key(CAT_MTP_EXT, 1003);
        public static Api._tagpropertykey PROP_RESPONSE_PARAMS            = Key(CAT_MTP_EXT, 1004);
        public static Api._tagpropertykey PROP_VENDOR_OPCODES             = Key(CAT_MTP_EXT, 1005);
        public static Api._tagpropertykey PROP_TRANSFER_CONTEXT           = Key(CAT_MTP_EXT, 1006);
        public static Api._tagpropertykey PROP_TRANSFER_TOTAL_DATA_SIZE   = Key(CAT_MTP_EXT, 1007);
        public static Api._tagpropertykey PROP_TRANSFER_NUM_BYTES_READ_REQ  = Key(CAT_MTP_EXT, 1008);
        public static Api._tagpropertykey PROP_TRANSFER_NUM_BYTES_READ    = Key(CAT_MTP_EXT, 1009);
        public static Api._tagpropertykey PROP_TRANSFER_NUM_BYTES_WRITE_REQ = Key(CAT_MTP_EXT, 1010);
        public static Api._tagpropertykey PROP_TRANSFER_NUM_BYTES_WRITTEN = Key(CAT_MTP_EXT, 1011);
        public static Api._tagpropertykey PROP_TRANSFER_DATA              = Key(CAT_MTP_EXT, 1012);
        public static Api._tagpropertykey PROP_OPTIMAL_BUFFER_SIZE        = Key(CAT_MTP_EXT, 1013);
        public static Api._tagpropertykey PROP_VENDOR_EXT_DESC            = Key(CAT_MTP_EXT, 1014);
    }

    class NikonDeviceInfo
    {
        public string DeviceId;
        public string FriendlyName;
        public string UsbPid;
    }

    class PtpSession : IDisposable
    {
        private readonly Api.IPortableDevice _dev;
        public string DeviceId { get; private set; }
        public string FriendlyName { get; private set; }
        public string UsbPid { get; private set; }

        public static List<NikonDeviceInfo> EnumerateNikonDevices()
        {
            var mgr = (IWpdManagerEx)new Api.PortableDeviceManagerClass();
            uint count = 0;
            mgr.GetDevices(null, ref count);
            var list = new List<NikonDeviceInfo>();
            if (count == 0) return list;
            var ids = new string[count];
            mgr.GetDevices(ids, ref count);

            var vidRe = new System.Text.RegularExpressions.Regex(
                @"(?:^|[\\#&])vid_04b0(?=[\\#&]|$)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase |
                System.Text.RegularExpressions.RegexOptions.CultureInvariant);
            var pidRe = new System.Text.RegularExpressions.Regex(
                @"(?:^|[\\#&])pid_([0-9a-f]{4})(?=[\\#&]|$)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase |
                System.Text.RegularExpressions.RegexOptions.CultureInvariant);

            for (int i = 0; i < count; i++)
            {
                string id = ids[i];
                if (String.IsNullOrEmpty(id) || !vidRe.IsMatch(id)) continue;
                uint nlen = 0;
                mgr.GetDeviceFriendlyName(id, null, ref nlen);
                string fname = "";
                if (nlen > 0)
                {
                    var buf = new char[nlen];
                    mgr.GetDeviceFriendlyName(id, buf, ref nlen);
                    fname = new string(buf).TrimEnd('\0');
                }
                var m = pidRe.Match(id);
                string pid = m.Success ? m.Groups[1].Value.ToUpperInvariant() : "";
                list.Add(new NikonDeviceInfo { DeviceId = id, FriendlyName = fname, UsbPid = pid });
            }
            return list;
        }

        public PtpSession(string deviceFilter)
        {
            var nikons = EnumerateNikonDevices();
            if (nikons.Count == 0)
                throw new Exception("No Nikon WPD camera (VID_04B0) found. Connect a Nikon camera via USB-C.");

            var matched = new List<NikonDeviceInfo>();
            if (String.IsNullOrEmpty(deviceFilter))
            {
                matched.AddRange(nikons);
            }
            else
            {
                string needle = deviceFilter.Trim();
                foreach (var d in nikons)
                {
                    if ((d.FriendlyName != null && d.FriendlyName.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0) ||
                        (d.UsbPid != null && d.UsbPid.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0) ||
                        (d.DeviceId != null && d.DeviceId.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0))
                    {
                        matched.Add(d);
                    }
                }
            }

            if (matched.Count == 0)
            {
                var names = new List<string>();
                foreach (var d in nikons) names.Add(d.FriendlyName + " (PID=" + d.UsbPid + ")");
                throw new Exception("No Nikon camera matched --device \"" + deviceFilter + "\". Connected: " + string.Join(", ", names.ToArray()));
            }
            if (matched.Count > 1)
            {
                var names = new List<string>();
                foreach (var d in matched) names.Add(d.FriendlyName + " (PID=" + d.UsbPid + ")");
                throw new Exception("Multiple Nikon cameras found (" + string.Join(", ", names.ToArray()) + "). Disconnect extras or pass --device <model_or_pid>.");
            }

            DeviceId = matched[0].DeviceId;
            FriendlyName = matched[0].FriendlyName;
            UsbPid = matched[0].UsbPid;

            var clientInfo = NewValues();
            var kName = WpdKeys.CLIENT_NAME;
            var kMaj = WpdKeys.CLIENT_MAJOR_VERSION;
            var kMin = WpdKeys.CLIENT_MINOR_VERSION;
            var kRev = WpdKeys.CLIENT_REVISION;
            clientInfo.SetStringValue(ref kName, "FurryKONPtpBridge");
            clientInfo.SetUnsignedIntegerValue(ref kMaj, 1);
            clientInfo.SetUnsignedIntegerValue(ref kMin, 0);
            clientInfo.SetUnsignedIntegerValue(ref kRev, 0);

            _dev = (Api.IPortableDevice)new Api.PortableDeviceClass();
            _dev.Open(DeviceId, clientInfo);
        }

        private static Api.IPortableDeviceValues NewValues()
        {
            return (Api.IPortableDeviceValues)new Types.PortableDeviceValuesClass();
        }

        private static Api.IPortableDevicePropVariantCollection NewUIntCollection(uint[] items)
        {
            var col = (Api.IPortableDevicePropVariantCollection)new Types.PortableDevicePropVariantCollectionClass();
            if (items != null)
            {
                int sz = Marshal.SizeOf(typeof(Api.tag_inner_PROPVARIANT));
                IntPtr p = Marshal.AllocHGlobal(sz);
                try
                {
                    foreach (uint v in items)
                    {
                        for (int i = 0; i < sz; i++) Marshal.WriteByte(p, i, 0);
                        Marshal.WriteInt16(p, 0, 19); // VT_UI4 = 19
                        Marshal.WriteInt32(p, 8, unchecked((int)v));
                        var pv = (Api.tag_inner_PROPVARIANT)Marshal.PtrToStructure(p, typeof(Api.tag_inner_PROPVARIANT));
                        col.Add(ref pv);
                    }
                }
                finally { Marshal.FreeHGlobal(p); }
            }
            return col;
        }

        private static uint[] ReadUIntCollection(Api.IPortableDevicePropVariantCollection col)
        {
            uint cnt = 0;
            col.GetCount(ref cnt);
            var res = new uint[cnt];
            int sz = Marshal.SizeOf(typeof(Api.tag_inner_PROPVARIANT));
            IntPtr p = Marshal.AllocHGlobal(sz);
            try
            {
                for (uint i = 0; i < cnt; i++)
                {
                    Api.tag_inner_PROPVARIANT pv = default(Api.tag_inner_PROPVARIANT);
                    col.GetAt(i, ref pv);
                    Marshal.StructureToPtr(pv, p, false);
                    short vt = Marshal.ReadInt16(p, 0);
                    if (vt == 18) res[i] = (uint)(ushort)Marshal.ReadInt16(p, 8);      // VT_UI2
                    else if (vt == 19 || vt == 3) res[i] = unchecked((uint)Marshal.ReadInt32(p, 8)); // VT_UI4 / VT_I4
                    else if (vt == 17) res[i] = Marshal.ReadByte(p, 8);                // VT_UI1
                    else res[i] = unchecked((uint)Marshal.ReadInt32(p, 8));
                }
            }
            finally { Marshal.FreeHGlobal(p); }
            return res;
        }

        private static byte[] GetBuffer(Api.IPortableDeviceValues vals, Api._tagpropertykey key)
        {
            IntPtr pPtr = Marshal.AllocHGlobal(IntPtr.Size);
            try
            {
                uint cb = 0;
                vals.GetBufferValue(ref key, pPtr, out cb);
                IntPtr nativeBuf = Marshal.ReadIntPtr(pPtr);
                try
                {
                    var dst = new byte[cb];
                    if (cb > 0 && nativeBuf != IntPtr.Zero) Marshal.Copy(nativeBuf, dst, 0, (int)cb);
                    return dst;
                }
                finally
                {
                    if (nativeBuf != IntPtr.Zero) Marshal.FreeCoTaskMem(nativeBuf);
                }
            }
            finally { Marshal.FreeHGlobal(pPtr); }
        }

        private static void CheckResult(Api.IPortableDeviceValues res, string ctx)
        {
            int hr = 0;
            var kHr = WpdKeys.COMMON_HRESULT;
            try { res.GetErrorValue(ref kHr, out hr); } catch { hr = 0; }
            if (hr < 0) throw new COMException(ctx + " failed with HRESULT 0x" + hr.ToString("X8"), hr);
        }

        private Api.IPortableDeviceValues SendMtp(uint cmdId, Action<Api.IPortableDeviceValues> fill)
        {
            var req = NewValues();
            var kCat = WpdKeys.COMMON_COMMAND_CATEGORY;
            var kId = WpdKeys.COMMON_COMMAND_ID;
            var cat = WpdKeys.CAT_MTP_EXT;
            req.SetGuidValue(ref kCat, ref cat);
            req.SetUnsignedIntegerValue(ref kId, cmdId);
            if (fill != null) fill(req);
            Api.IPortableDeviceValues res;
            _dev.SendCommand(0, req, out res);
            CheckResult(res, "WPD MTP cmd " + cmdId);
            return res;
        }

        public string GetVendorExtensionDescription()
        {
            var res = SendMtp(WpdKeys.CMD_GET_VENDOR_EXTENSION_DESCRIPTION, null);
            var k = WpdKeys.PROP_VENDOR_EXT_DESC;
            string s;
            res.GetStringValue(ref k, out s);
            return s ?? "";
        }

        public uint[] GetSupportedVendorOpcodes()
        {
            var res = SendMtp(WpdKeys.CMD_GET_SUPPORTED_VENDOR_OPCODES, null);
            var k = WpdKeys.PROP_VENDOR_OPCODES;
            Api.IPortableDevicePropVariantCollection col;
            res.GetIPortableDevicePropVariantCollectionValue(ref k, out col);
            return ReadUIntCollection(col);
        }

        public Tuple<uint, uint[]> ExecNoData(uint opcode, uint[] opParams)
        {
            var res = SendMtp(WpdKeys.CMD_EXECUTE_COMMAND_WITHOUT_DATA_PHASE, req => {
                var kOp = WpdKeys.PROP_OPERATION_CODE;
                var kPr = WpdKeys.PROP_OPERATION_PARAMS;
                req.SetUnsignedIntegerValue(ref kOp, opcode);
                req.SetIPortableDevicePropVariantCollectionValue(ref kPr, NewUIntCollection(opParams));
            });
            uint respCode = 0;
            var kRc = WpdKeys.PROP_RESPONSE_CODE;
            res.GetUnsignedIntegerValue(ref kRc, out respCode);
            uint[] respParams = new uint[0];
            try
            {
                var kRp = WpdKeys.PROP_RESPONSE_PARAMS;
                Api.IPortableDevicePropVariantCollection col;
                res.GetIPortableDevicePropVariantCollectionValue(ref kRp, out col);
                respParams = ReadUIntCollection(col);
            }
            catch { }
            return Tuple.Create(respCode, respParams);
        }

        public Tuple<uint, uint[], byte[]> ExecRead(uint opcode, uint[] opParams)
        {
            var init = SendMtp(WpdKeys.CMD_EXECUTE_COMMAND_WITH_DATA_TO_READ, req => {
                var kOp = WpdKeys.PROP_OPERATION_CODE;
                var kPr = WpdKeys.PROP_OPERATION_PARAMS;
                req.SetUnsignedIntegerValue(ref kOp, opcode);
                req.SetIPortableDevicePropVariantCollectionValue(ref kPr, NewUIntCollection(opParams));
            });

            var kCtx = WpdKeys.PROP_TRANSFER_CONTEXT;
            var kTot = WpdKeys.PROP_TRANSFER_TOTAL_DATA_SIZE;
            var kOpt = WpdKeys.PROP_OPTIMAL_BUFFER_SIZE;
            string ctx;
            init.GetStringValue(ref kCtx, out ctx);
            ulong total = 0;
            try { init.GetUnsignedLargeIntegerValue(ref kTot, out total); } catch { total = 0; }
            uint optBuf = 262144;
            try { init.GetUnsignedIntegerValue(ref kOpt, out optBuf); } catch { }
            if (optBuf == 0) optBuf = 262144;

            var ms = new MemoryStream();
            bool needEnd = true;
            try
            {
                ulong remaining = total;
                while (true)
                {
                    uint toRead = total > 0 ? (uint)Math.Min((ulong)optBuf, remaining) : optBuf;
                    if (total > 0 && toRead == 0) break;
                    var chunk = new byte[toRead];
                    var rdRes = SendMtp(WpdKeys.CMD_READ_DATA, req => {
                        var kc = WpdKeys.PROP_TRANSFER_CONTEXT;
                        var kn = WpdKeys.PROP_TRANSFER_NUM_BYTES_READ_REQ;
                        var kd = WpdKeys.PROP_TRANSFER_DATA;
                        req.SetStringValue(ref kc, ctx);
                        req.SetUnsignedIntegerValue(ref kn, toRead);
                        req.SetBufferValue(ref kd, ref chunk[0], toRead);
                    });
                    var kGot = WpdKeys.PROP_TRANSFER_NUM_BYTES_READ;
                    uint got = 0;
                    rdRes.GetUnsignedIntegerValue(ref kGot, out got);
                    if (got > 0)
                    {
                        var data = GetBuffer(rdRes, WpdKeys.PROP_TRANSFER_DATA);
                        ms.Write(data, 0, (int)Math.Min((uint)data.Length, got));
                        if (total > 0) remaining = remaining > got ? remaining - got : 0;
                    }
                    if (got == 0 || (total > 0 && remaining == 0) || (total == 0 && got < toRead)) break;
                }

                var endRes = SendMtp(WpdKeys.CMD_END_DATA_TRANSFER, req => {
                    var kc = WpdKeys.PROP_TRANSFER_CONTEXT;
                    req.SetStringValue(ref kc, ctx);
                });
                needEnd = false;

                uint respCode = 0;
                var kRc = WpdKeys.PROP_RESPONSE_CODE;
                endRes.GetUnsignedIntegerValue(ref kRc, out respCode);
                uint[] respParams = new uint[0];
                try
                {
                    var kRp = WpdKeys.PROP_RESPONSE_PARAMS;
                    Api.IPortableDevicePropVariantCollection col;
                    endRes.GetIPortableDevicePropVariantCollectionValue(ref kRp, out col);
                    respParams = ReadUIntCollection(col);
                }
                catch { }
                return Tuple.Create(respCode, respParams, ms.ToArray());
            }
            finally
            {
                if (needEnd && !string.IsNullOrEmpty(ctx))
                {
                    try { SendMtp(WpdKeys.CMD_END_DATA_TRANSFER, req => { var kc = WpdKeys.PROP_TRANSFER_CONTEXT; req.SetStringValue(ref kc, ctx); }); } catch { }
                }
            }
        }

        public Tuple<uint, uint[]> ExecWrite(uint opcode, uint[] opParams, byte[] payload)
        {
            if (payload == null) payload = new byte[0];
            var init = SendMtp(WpdKeys.CMD_EXECUTE_COMMAND_WITH_DATA_TO_WRITE, req => {
                var kOp = WpdKeys.PROP_OPERATION_CODE;
                var kPr = WpdKeys.PROP_OPERATION_PARAMS;
                var kTot = WpdKeys.PROP_TRANSFER_TOTAL_DATA_SIZE;
                req.SetUnsignedIntegerValue(ref kOp, opcode);
                req.SetIPortableDevicePropVariantCollectionValue(ref kPr, NewUIntCollection(opParams));
                req.SetUnsignedLargeIntegerValue(ref kTot, (ulong)payload.Length);
            });

            var kCtx = WpdKeys.PROP_TRANSFER_CONTEXT;
            var kOpt = WpdKeys.PROP_OPTIMAL_BUFFER_SIZE;
            string ctx;
            init.GetStringValue(ref kCtx, out ctx);
            uint optBuf = 262144;
            try { init.GetUnsignedIntegerValue(ref kOpt, out optBuf); } catch { }
            if (optBuf == 0) optBuf = 262144;

            bool needEnd = true;
            try
            {
                int off = 0;
                while (off < payload.Length)
                {
                    int take = (int)Math.Min((long)optBuf, payload.Length - off);
                    var chunk = new byte[take];
                    Buffer.BlockCopy(payload, off, chunk, 0, take);
                    var wrRes = SendMtp(WpdKeys.CMD_WRITE_DATA, req => {
                        var kc = WpdKeys.PROP_TRANSFER_CONTEXT;
                        var kn = WpdKeys.PROP_TRANSFER_NUM_BYTES_WRITE_REQ;
                        var kd = WpdKeys.PROP_TRANSFER_DATA;
                        req.SetStringValue(ref kc, ctx);
                        req.SetUnsignedIntegerValue(ref kn, (uint)take);
                        req.SetBufferValue(ref kd, ref chunk[0], (uint)take);
                    });
                    var kWr = WpdKeys.PROP_TRANSFER_NUM_BYTES_WRITTEN;
                    uint written = 0;
                    wrRes.GetUnsignedIntegerValue(ref kWr, out written);
                    if (written == 0) throw new Exception("WPD WRITE_DATA wrote 0 bytes");
                    off += (int)written;
                }

                var endRes = SendMtp(WpdKeys.CMD_END_DATA_TRANSFER, req => {
                    var kc = WpdKeys.PROP_TRANSFER_CONTEXT;
                    req.SetStringValue(ref kc, ctx);
                });
                needEnd = false;

                uint respCode = 0;
                var kRc = WpdKeys.PROP_RESPONSE_CODE;
                endRes.GetUnsignedIntegerValue(ref kRc, out respCode);
                uint[] respParams = new uint[0];
                try
                {
                    var kRp = WpdKeys.PROP_RESPONSE_PARAMS;
                    Api.IPortableDevicePropVariantCollection col;
                    endRes.GetIPortableDevicePropVariantCollectionValue(ref kRp, out col);
                    respParams = ReadUIntCollection(col);
                }
                catch { }
                return Tuple.Create(respCode, respParams);
            }
            finally
            {
                if (needEnd && !string.IsNullOrEmpty(ctx))
                {
                    try { SendMtp(WpdKeys.CMD_END_DATA_TRANSFER, req => { var kc = WpdKeys.PROP_TRANSFER_CONTEXT; req.SetStringValue(ref kc, ctx); }); } catch { }
                }
            }
        }

        public void Dispose()
        {
            try { _dev.Close(); } catch { }
        }
    }

    class Program
    {
        static uint ParseU32(string s)
        {
            s = s.Trim();
            if (s.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
                return uint.Parse(s.Substring(2), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
            return uint.Parse(s, CultureInfo.InvariantCulture);
        }

        static byte[] ParseHex(string hex)
        {
            hex = hex.Replace(" ", "").Replace("-", "").Replace("_", "").Trim();
            if (hex.Length % 2 != 0) throw new ArgumentException("Hex length must be even");
            var b = new byte[hex.Length / 2];
            for (int i = 0; i < b.Length; i++)
                b[i] = byte.Parse(hex.Substring(i * 2, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
            return b;
        }

        static string JsonEscape(string s)
        {
            if (s == null) return "";
            var sb = new StringBuilder();
            foreach (char c in s)
            {
                if (c == '\\') sb.Append("\\\\");
                else if (c == '"') sb.Append("\\\"");
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\t') sb.Append("\\t");
                else if (c < 32) sb.AppendFormat("\\u{0:x4}", (int)c);
                else sb.Append(c);
            }
            return sb.ToString();
        }

        static string FormatU32Array(uint[] arr)
        {
            var sb = new StringBuilder("[");
            for (int i = 0; i < arr.Length; i++)
            {
                if (i > 0) sb.Append(",");
                sb.AppendFormat("\"0x{0:X}\"", arr[i]);
            }
            sb.Append("]");
            return sb.ToString();
        }

        static string RunCommand(PtpSession sess, string[] args)
        {
            string cmd = args[0].ToLowerInvariant();
            if (cmd == "info")
            {
                string desc = "";
                try { desc = sess.GetVendorExtensionDescription(); } catch (Exception ex) { desc = "ERR:" + ex.Message; }
                return string.Format("{{\"ok\":true,\"bridge_protocol\":3,\"usb_vid\":\"04B0\",\"usb_pid\":\"{0}\",\"device_id\":\"{1}\",\"friendly_name\":\"{2}\",\"vendor_ext\":\"{3}\"}}",
                    JsonEscape(sess.UsbPid ?? ""), JsonEscape(sess.DeviceId), JsonEscape(sess.FriendlyName), JsonEscape(desc));
            }
            if (cmd == "opcodes")
            {
                var ops = sess.GetSupportedVendorOpcodes();
                return string.Format("{{\"ok\":true,\"count\":{0},\"opcodes\":{1}}}", ops.Length, FormatU32Array(ops));
            }
            if (cmd == "nodata")
            {
                uint op = ParseU32(args[1]);
                var prms = new List<uint>();
                for (int i = 2; i < args.Length; i++) prms.Add(ParseU32(args[i]));
                var r = sess.ExecNoData(op, prms.ToArray());
                return string.Format("{{\"ok\":true,\"opcode\":\"0x{0:X4}\",\"resp\":\"0x{1:X4}\",\"params\":{2}}}",
                    op, r.Item1, FormatU32Array(r.Item2));
            }
            if (cmd == "read")
            {
                uint op = ParseU32(args[1]);
                string outFile = null;
                var prms = new List<uint>();
                for (int i = 2; i < args.Length; i++)
                {
                    if (args[i] == "--out-b64" && i + 1 < args.Length)
                        outFile = new UTF8Encoding(false, true).GetString(Convert.FromBase64String(args[++i]));
                    else if (args[i] == "--out" && i + 1 < args.Length) { outFile = args[++i]; }
                    else prms.Add(ParseU32(args[i]));
                }
                var r = sess.ExecRead(op, prms.ToArray());
                if (!string.IsNullOrEmpty(outFile))
                {
                    File.WriteAllBytes(outFile, r.Item3);
                    return string.Format("{{\"ok\":true,\"opcode\":\"0x{0:X4}\",\"resp\":\"0x{1:X4}\",\"params\":{2},\"bytes\":{3},\"out\":\"{4}\"}}",
                        op, r.Item1, FormatU32Array(r.Item2), r.Item3.Length, JsonEscape(outFile));
                }
                return string.Format("{{\"ok\":true,\"opcode\":\"0x{0:X4}\",\"resp\":\"0x{1:X4}\",\"params\":{2},\"bytes\":{3},\"data_b64\":\"{4}\"}}",
                    op, r.Item1, FormatU32Array(r.Item2), r.Item3.Length, Convert.ToBase64String(r.Item3));
            }
            if (cmd == "write")
            {
                uint op = ParseU32(args[1]);
                string spec = args[2];
                byte[] payload = spec.StartsWith("@") ? File.ReadAllBytes(spec.Substring(1)) : ParseHex(spec);
                var prms = new List<uint>();
                for (int i = 3; i < args.Length; i++) prms.Add(ParseU32(args[i]));
                var r = sess.ExecWrite(op, prms.ToArray(), payload);
                return string.Format("{{\"ok\":true,\"opcode\":\"0x{0:X4}\",\"resp\":\"0x{1:X4}\",\"params\":{2},\"written\":{3}}}",
                    op, r.Item1, FormatU32Array(r.Item2), payload.Length);
            }
            throw new ArgumentException("Unknown command: " + cmd);
        }

        static string FormatDevicesJson(List<NikonDeviceInfo> devices)
        {
            var sb = new StringBuilder("[");
            for (int i = 0; i < devices.Count; i++)
            {
                if (i > 0) sb.Append(",");
                sb.AppendFormat("{{\"usb_vid\":\"04B0\",\"usb_pid\":\"{0}\",\"friendly_name\":\"{1}\",\"device_id\":\"{2}\"}}",
                    JsonEscape(devices[i].UsbPid ?? ""),
                    JsonEscape(devices[i].FriendlyName ?? ""),
                    JsonEscape(devices[i].DeviceId ?? ""));
            }
            sb.Append("]");
            return sb.ToString();
        }

        [STAThread]
        static int Main(string[] args)
        {
            Console.InputEncoding = new UTF8Encoding(false);
            Console.OutputEncoding = new UTF8Encoding(false);
            string deviceFilter = null;
            var cmdArgs = new List<string>();
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--device" && i + 1 < args.Length)
                    deviceFilter = args[++i];
                else if (args[i] == "--device-b64" && i + 1 < args.Length)
                    deviceFilter = new UTF8Encoding(false, true).GetString(Convert.FromBase64String(args[++i]));
                else
                    cmdArgs.Add(args[i]);
            }
            if (cmdArgs.Count == 0)
            {
                Console.WriteLine("Usage: Z5iiPtpBridge.exe [--device <model_or_pid>] <list|info|opcodes|nodata|read|write|serve> [args...]");
                return 2;
            }
            try
            {
                if (cmdArgs[0].Equals("list", StringComparison.OrdinalIgnoreCase))
                {
                    var devs = PtpSession.EnumerateNikonDevices();
                    Console.WriteLine("{\"ok\":true,\"bridge_protocol\":3,\"count\":" + devs.Count + ",\"devices\":" + FormatDevicesJson(devs) + "}");
                    return 0;
                }
                using (var sess = new PtpSession(deviceFilter))
                {
                    if (cmdArgs[0].Equals("serve", StringComparison.OrdinalIgnoreCase))
                    {
                        Console.WriteLine(RunCommand(sess, new[] { "info" }));
                        Console.Out.Flush();
                        string line;
                        while ((line = Console.ReadLine()) != null)
                        {
                            line = line.Trim();
                            if (line.Length == 0) continue;
                            if (line.Equals("quit", StringComparison.OrdinalIgnoreCase) || line.Equals("exit", StringComparison.OrdinalIgnoreCase)) break;
                            try
                            {
                                var parts = line.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                                Console.WriteLine(RunCommand(sess, parts));
                            }
                            catch (Exception ex)
                            {
                                Console.WriteLine("{\"ok\":false,\"error\":\"" + JsonEscape(ex.Message) + "\"}");
                            }
                            Console.Out.Flush();
                        }
                        return 0;
                    }
                    Console.WriteLine(RunCommand(sess, cmdArgs.ToArray()));
                    return 0;
                }
            }
            catch (Exception ex)
            {
                Console.WriteLine("{\"ok\":false,\"error\":\"" + JsonEscape(ex.Message) + "\"}");
                return 1;
            }
        }
    }
}
