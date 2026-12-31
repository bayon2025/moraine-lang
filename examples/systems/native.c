#include "demo.h"
#ifdef MORAINE_NODE
#include <node_api.h>
NAPI_MODULE_INIT() {
    napi_value result;
    if (napi_create_int32(env,demo_answer(),&result)!=napi_ok) return NULL;
    return result;
}
#else
#include <stdio.h>
int main(void) {
    printf("%d\n",(int)demo_answer());
    return 0;
}
#endif
