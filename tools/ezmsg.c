/* ezmsg — send one AutoEZ-protocol command to a running EZNEC and print the
 * response. Usage: ezmsg <hwndRequest> <hwndResponse> <command>
 * The command goes to EZNEC's hidden Request textbox via WM_SETTEXT (EZNEC
 * executes it inside the message call, so long calculations block here);
 * the response is read from the Response textbox via WM_GETTEXT. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv)
{
    HWND req, resp;
    char buf[8192] = {0};
    int n;

    if (argc < 4) {
        fprintf(stderr, "usage: ezmsg <hwndReq> <hwndResp> <command>\n");
        return 2;
    }
    req  = (HWND)(ULONG_PTR)strtoul(argv[1], NULL, 0);
    resp = (HWND)(ULONG_PTR)strtoul(argv[2], NULL, 0);

    if (!IsWindow(req) || !IsWindow(resp)) {
        fprintf(stderr, "ezmsg: stale window handles\n");
        return 3;
    }
    SendMessageA(req, WM_SETTEXT, 0, (LPARAM)argv[3]);
    n = (int)SendMessageA(resp, WM_GETTEXT, sizeof(buf), (LPARAM)buf);
    printf("%.*s\n", n, buf);
    return 0;
}
