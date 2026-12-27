#ifndef MORAINE_MYSQL_SQL_H
#define MORAINE_MYSQL_SQL_H
#include <stddef.h>
// Number of anonymous parameters (0..8), or -1 for unsupported syntax.
int moraine_mysql_sql_params(const char *sql,size_t len);
#endif
