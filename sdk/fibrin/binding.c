// Adapt Tailcat ABI v1 out-parameters to signed Blood results.
// Handles are process-local and monotonically assigned. No Go or Blood
// pointer is retained across the boundary.
#include "lib/tailcat.h"
#include <string.h>

static int64_t handle(int rc, tc_handle h) {
    if (rc != TC_OK) return -rc;
    if (!h || h > INT64_MAX) {
        if (h) tc_close(h, NULL);
        return -TC_FAILURE;
    }
    return (int64_t)h;
}

int64_t mesh_new(int server, const char *config) {
    if (tc_abi_version() != 1) return -TC_FAILURE;
    tc_handle h = 0;
    int rc = server ? tc_server_new((char *)config, &h, NULL)
                    : tc_client_new((char *)config, &h, NULL);
    return handle(rc, h);
}

int64_t mesh_token(int64_t ns) {
    tc_handle h = 0;
    int rc = tc_token_new(ns, &h, NULL);
    return handle(rc, h);
}

int64_t mesh_open(int listen, uint64_t id, uint64_t token, uint16_t port, int proto) {
    tc_handle h = 0;
    int rc = listen ? tc_server_listen(id, token, port, proto, &h, NULL)
                    : tc_client_dial(id, token, port, proto, &h, NULL);
    return handle(rc, h);
}

int64_t mesh_accept(uint64_t id, uint64_t token) {
    tc_handle h = 0;
    int rc = tc_listener_accept(id, token, &h, NULL);
    return handle(rc, h);
}

int64_t mesh_read(uint64_t id, uint64_t token, uint8_t *buf, size_t len) {
    size_t n = 0;
    int rc = tc_conn_read(id, token, buf, len, &n, NULL);
    return n ? (int64_t)n : -rc;
}

int64_t mesh_write(uint64_t id, uint64_t token, const uint8_t *buf, size_t len) {
    size_t n = 0;
    int rc = tc_conn_write(id, token, (void *)buf, len, &n, NULL);
    return n ? (int64_t)n : -rc;
}

static int64_t copy_text(int rc, char *text, uint8_t *out, size_t len) {
    if (rc) return -rc;
    size_t n = strlen(text);
    if (n <= len) memcpy(out, text, n);
    tc_free(text);
    return n <= len ? (int64_t)n : -TC_FAILURE;
}

int64_t mesh_info(uint64_t id, uint64_t token, uint8_t *out, size_t len) {
    char *text = NULL;
    int rc = tc_info(id, token, &text, NULL);
    return copy_text(rc, text, out, len);
}

int64_t mesh_key(uint8_t *out, size_t len) {
    char *text = NULL;
    int rc = tc_key_generate(&text, NULL);
    return copy_text(rc, text, out, len);
}

int64_t mesh_ping(uint64_t id, uint64_t token) {
    int32_t ms = 0;
    int rc = tc_client_ping(id, token, &ms, NULL);
    return rc ? -rc : ms;
}

int32_t mesh_admit(uint64_t id, uint64_t token, const char *key, int allow) {
    return allow ? tc_server_allow_client(id, token, (char *)key, NULL)
                 : tc_server_disallow_client(id, token, (char *)key, NULL);
}

int32_t mesh_start(uint64_t id, uint64_t token) { return tc_server_start(id, token, NULL); }
int32_t mesh_finish(uint64_t id, uint64_t token) { return tc_conn_close_write(id, token, NULL); }
int32_t mesh_drain(uint64_t id, uint64_t token) { return tc_drain(id, token, NULL); }
int32_t mesh_cancel(uint64_t id) { return tc_token_cancel(id, NULL); }
int32_t mesh_close(uint64_t id) { return tc_close(id, NULL); }

int64_t mesh_disco(uint64_t id, uint64_t token, uint8_t *out, size_t len) {
    char *text = NULL;
    int rc = tc_client_disco_ping(id, token, &text, NULL);
    return copy_text(rc, text, out, len);
}

int64_t mesh_readable(uint64_t id) {
    int32_t ready = 0;
    int rc = tc_conn_readable(id, &ready, NULL);
    return rc ? -rc : ready;
}

int64_t mesh_resolve(uint64_t token, const char *addr, const char *url, uint8_t *out, size_t len) {
    char *text = NULL;
    int rc = tc_address_resolve(token, (char *)addr, (char *)url, &text, NULL);
    return copy_text(rc, text, out, len);
}

int64_t mesh_parse(const char *addr, uint8_t *out, size_t len) {
    char *text = NULL;
    int rc = tc_address_parse((char *)addr, &text, NULL);
    return copy_text(rc, text, out, len);
}
