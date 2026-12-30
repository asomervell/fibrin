// Package native is the sole ABI boundary between Fibrin and the Go network runtime.
package native

/*
#cgo LDFLAGS: ${SRCDIR}/libfibrin.a
#include "fibrin.h"
*/
import "C"
import (
	"encoding/json"
	"errors"
	"unsafe"
)

func ptr(b []byte) *C.uint8_t { return (*C.uint8_t)(unsafe.Pointer(unsafe.SliceData(b))) }
func size(b []byte) C.size_t  { return C.size_t(len(b)) }

var invalid = errors.New("invalid Fibrin input")

type Address struct {
	Node, Disco, PSK []byte
	Hybrid           bool
	Region           int64
	Regions          json.RawMessage
}

func Encode(a Address) (string, error) {
	out := make([]byte, 256+2*len(a.Regions))
	n := C.fb_encode(ptr(a.Node), size(a.Node), ptr(a.Disco), size(a.Disco), ptr(a.PSK), size(a.PSK),
		C.bool(a.Hybrid), C.int64_t(a.Region), ptr(a.Regions), size(a.Regions), ptr(out), size(out))
	if n == 0 || n > 65536 {
		return "", invalid
	}
	return string(out[:n]), nil
}

func Decode(s string) (a Address, err error) {
	if len(s) < 3 || len(s) > 65536 {
		return a, invalid
	}
	b, out := []byte(s), make([]byte, 512+4*len(s))
	defer clear(out)
	n := C.fb_decode(ptr(b), size(b), ptr(out), size(out))
	if n > C.uint64_t(len(out)) && n <= 4<<20 {
		out = make([]byte, int(n))
		defer clear(out)
		n = C.fb_decode(ptr(b), size(b), ptr(out), size(out))
	}
	if n == 0 || n > C.uint64_t(len(out)) {
		return a, invalid
	}
	err = json.Unmarshal(out[:n], &a)
	if len(a.PSK) == 0 {
		a.PSK = nil
	}
	return
}

func PeerIP(key [32]byte) (out [16]byte) {
	if C.fb_peer_ip(ptr(key[:]), 32, ptr(out[:]), 16) != 16 {
		panic("Fibrin peer IP failed")
	}
	return
}

func Ping(node, disco []byte) []byte {
	b := make([]byte, 69)
	n := C.fb_ping(ptr(node), size(node), ptr(disco), size(disco), ptr(b), size(b))
	return b[:n]
}

func Pong() []byte {
	b := make([]byte, 5)
	n := C.fb_pong(ptr(b), size(b))
	return b[:n]
}

func Packet(b []byte) uint8 { return uint8(C.fb_packet(ptr(b), size(b))) }

func Hello(b []byte) (out [72]byte, ok bool) {
	n := C.fb_hello(ptr(b), size(b), ptr(out[:]), 72)
	return out, n == 72
}

type ServeSet struct {
	Ports    []uint16
	Services []string
	Targets  []struct {
		Port    uint16
		Address string
	}
	Socket string
}

func Serve(spec string) (s ServeSet, err error) {
	b, out := []byte(spec), make([]byte, 512*1024+8*len(spec))
	n := C.fb_serve(ptr(b), size(b), ptr(out), size(out))
	if n == 0 {
		return s, invalid
	}
	if out[0] != '{' {
		return s, errors.New(string(out[:n]))
	}
	err = json.Unmarshal(out[:n], &s)
	return
}

type Mapping struct {
	Listen, Target string
	Port           uint16
}

func Forward(bind, spec string) (m Mapping, err error) {
	host, b := []byte(bind), []byte(spec)
	out := make([]byte, 128+8*(len(host)+len(b)))
	n := C.fb_forward(ptr(host), size(host), ptr(b), size(b), ptr(out), size(out))
	if n == 0 {
		return m, invalid
	}
	err = json.Unmarshal(out[:n], &m)
	return
}

func ValidateDNS(name string) error {
	b, out := []byte(name), make([]byte, 128)
	n := C.fb_dns(ptr(b), size(b), ptr(out), size(out))
	if n == 0 {
		return invalid
	}
	if string(out[:n]) == "ok" {
		return nil
	}
	return errors.New(string(out[:n]))
}

type Admission uint8

const (
	Ignore Admission = iota
	Acknowledge
	ResetPath
	Ask
	Register
)

func Admit(known, restarted, restricted, pending bool) Admission {
	return Admission(C.fb_admit(C.bool(known), C.bool(restarted), C.bool(restricted), C.bool(pending)))
}

type Handler uint8

const (
	Refuse Handler = iota
	SSH
	Performance
	Proxy
	Command
	Socket
	Exit
	Stdout
)

func Select(port, perfPort uint16, listed, ssh, perf, command, socket, exit, once bool) Handler {
	return Handler(C.fb_handler(C.uint16_t(port), C.uint16_t(perfPort), C.bool(listed), C.bool(ssh),
		C.bool(perf), C.bool(command), C.bool(socket), C.bool(exit), C.bool(once)))
}
