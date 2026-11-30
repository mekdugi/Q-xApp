#ifndef QXAPP_TS_CLASSIFY_H
#define QXAPP_TS_CLASSIFY_H

#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>
#include <limits.h>

#ifndef QXAPP_TS_N_UE
#define QXAPP_TS_N_UE 4
#endif
#ifndef QXAPP_TS_N_CELL
#define QXAPP_TS_N_CELL 3
#endif

typedef enum {
  TS_FB_NONE = 0,
  TS_FB_INVALID_CLI,
  TS_FB_TIMEOUT,
  TS_FB_NONZERO_EXIT,
  TS_FB_NO_CANDIDATE,
  TS_FB_PARSE,
  TS_FB_METHOD,
  TS_FB_CAPABILITY,
  TS_FB_FEASIBILITY,
  TS_FB_MAX
} ts_fallback_reason_t;

static inline const char *ts_fb_name(ts_fallback_reason_t r)
{
  switch (r) {
    case TS_FB_NONE:        return "none";
    case TS_FB_INVALID_CLI: return "invalid-cli";
    case TS_FB_TIMEOUT:     return "timeout";
    case TS_FB_NONZERO_EXIT:return "nonzero-exit";
    case TS_FB_NO_CANDIDATE:return "no-candidate";
    case TS_FB_PARSE:       return "parse-failure";
    case TS_FB_METHOD:      return "method-mismatch";
    case TS_FB_CAPABILITY:  return "capability-unsupported";
    case TS_FB_FEASIBILITY: return "feasibility-reject";
    default:                return "unknown";
  }
}

static inline int ts_json_ws(char c)
{
  return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

static inline int ts_json_obj_delim(char c)
{
  return c == ',' || c == '}';
}

static inline int ts_json_str(const char *buf, const char *key, char *out,
                              size_t cap)
{
  char pat[64];
  snprintf(pat, sizeof(pat), "\"%s\"", key);
  const char *p = strstr(buf, pat);
  if (!p) return 0;
  p = strchr(p + strlen(pat), ':');
  if (!p) return 0;
  p++;
  while (ts_json_ws(*p)) p++;
  if (*p != '"') return 0;
  p++;
  size_t i = 0;
  while (*p && *p != '"' && i + 1 < cap) out[i++] = *p++;
  out[i] = '\0';
  if (*p != '"') return 0;
  p++;
  while (ts_json_ws(*p)) p++;
  if (!ts_json_obj_delim(*p)) return 0;
  return 1;
}

static inline int ts_json_bool(const char *buf, const char *key, int *out)
{
  char pat[64];
  snprintf(pat, sizeof(pat), "\"%s\"", key);
  const char *p = strstr(buf, pat);
  if (!p) return 0;
  p = strchr(p + strlen(pat), ':');
  if (!p) return 0;
  p++;
  while (ts_json_ws(*p)) p++;
  const char *after = NULL;
  int val = -1;
  if (strncmp(p, "true", 4) == 0)  { after = p + 4; val = 1; }
  else if (strncmp(p, "false", 5) == 0) { after = p + 5; val = 0; }
  if (!after) return 0;
  while (ts_json_ws(*after)) after++;
  if (!ts_json_obj_delim(*after)) return 0;
  *out = val;
  return 1;
}

static inline int ts_parse_int_array4(const char *p, int out[4],
                                      const char **endp)
{
  if (!p || *p != '[') return 0;
  p++;
  for (int i = 0; i < 4; i++) {
    while (ts_json_ws(*p)) p++;
    char *e = NULL;
    errno = 0;
    long v = strtol(p, &e, 10);
    if (e == p) return 0;

    if (errno == ERANGE || v < (long) INT_MIN || v > (long) INT_MAX)
      return 0;
    out[i] = (int) v;
    p = e;
    while (ts_json_ws(*p)) p++;
    if (i < 3) {
      if (*p != ',') return 0;
      p++;
    } else {
      if (*p != ']') return 0;
      p++;
    }
  }
  *endp = p;
  return 1;
}

static inline ts_fallback_reason_t
ts_classify_run_failure(int exit_code, const char *err)
{
  if (!err) err = "";
  if (exit_code == 124)
    return TS_FB_TIMEOUT;
  if (strstr(err, "no accepted candidate") ||
      strstr(err, "no feasible assignment"))
    return TS_FB_NO_CANDIDATE;

  if (strstr(err, "is a legacy-two-stage argument") ||
      strstr(err, "cannot be mixed") ||
      strstr(err, "requires --aa-mode") ||
      strstr(err, "--aa-iter requires") ||
      strstr(err, "fixed requires --aa-iter") ||
      strstr(err, "deprecated alias") ||
      strstr(err, "--max-per-cell must be") ||
      strstr(err, "--qual-lambda must be") ||
      strstr(err, "--seed must be") ||
      strstr(err, "max_per_cell must be") ||
      strstr(err, "utility_threshold") ||
      strstr(err, "utility_fractional_bits") ||
      strstr(err, "must be in [") ||
      strstr(err, "must be >= ") ||
      strstr(err, "structurally infeasible"))
    return TS_FB_INVALID_CLI;
  return TS_FB_NONZERO_EXIT;
}

static inline int
ts_validate_result(const char *buf, const char *req_method,
                   const char *req_family, const char *req_cmode, int cap,
                   int assignment_out[QXAPP_TS_N_UE],
                   ts_fallback_reason_t *reason)
{
  int tmp[QXAPP_TS_N_UE];
  const char *after = NULL;

  const char *p = strstr(buf, "\"assignment\"");
  if (p) p = strchr(p + strlen("\"assignment\""), ':');
  if (p) {
    p++;
    while (ts_json_ws(*p)) p++;
  }

  if (!p || *p != '[' || !ts_parse_int_array4(p, tmp, &after)) {
    *reason = TS_FB_PARSE;
    return 0;
  }
  while (ts_json_ws(*after)) after++;
  if (!ts_json_obj_delim(*after)) {
    *reason = TS_FB_PARSE;
    return 0;
  }
  char method[96] = "?";
  ts_json_str(buf, "method", method, sizeof(method));
  if (strcmp(method, req_method) != 0) {
    *reason = TS_FB_METHOD;
    return 0;
  }
  char fam[32] = "", cmode[32] = "";
  int formal = 0;
  int have_fam = ts_json_str(buf, "solver_family", fam, sizeof(fam));
  int have_cmode = ts_json_str(buf, "constraint_mode", cmode, sizeof(cmode));
  int have_formal = ts_json_bool(buf, "formal_aa", &formal);
  if (!have_fam || !have_cmode || !have_formal ||
      strcmp(fam, req_family) != 0 || strcmp(cmode, req_cmode) != 0 ||
      !formal) {
    *reason = TS_FB_CAPABILITY;
    return 0;
  }
  int load[QXAPP_TS_N_CELL] = {0};
  for (int u = 0; u < QXAPP_TS_N_UE; u++) {
    if (tmp[u] < 0 || tmp[u] >= QXAPP_TS_N_CELL) {
      *reason = TS_FB_FEASIBILITY;
      return 0;
    }
    load[tmp[u]]++;
  }
  for (int c = 0; c < QXAPP_TS_N_CELL; c++) {
    if (load[c] > cap) {
      *reason = TS_FB_FEASIBILITY;
      return 0;
    }
  }
  for (int u = 0; u < QXAPP_TS_N_UE; u++) assignment_out[u] = tmp[u];
  *reason = TS_FB_NONE;
  return 1;
}

#endif
