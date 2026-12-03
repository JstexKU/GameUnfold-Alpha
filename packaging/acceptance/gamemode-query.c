/* Query through the distro's public client header, without requesting GameMode. */
#include <gamemode_client.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv)
{
    int status = gamemode_query_status();
    if (status < 0) {
        fprintf(stderr, "GameMode query failed: %s\n", gamemode_error_string());
        return 1;
    }
    printf("GU_GAMEMODE_CLIENT_STATUS=%d\n", status);
    if (argc == 1)
        return 0;
    if (argc != 3)
        return 2;
    return status == atoi(argv[2]) ? 0 : 3;
}
