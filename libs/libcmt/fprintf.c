/*
FPRINTF.C

symbols in this file:
	_fprintf (.text, 0x5E)
*/

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>

/* ---------- external code */

int __cdecl _output(
	FILE *stream,
	char const *format,
	va_list arguments);

int __cdecl _stbuf(
	FILE *stream);

void __cdecl _ftbuf(
	int temporary_buffer,
	FILE *stream);

void __cdecl _lock_file(
	FILE *stream);

void __cdecl _unlock_file(
	FILE *stream);

/* ---------- public code */

int __cdecl fprintf(
	FILE *stream,
	char const *format,
	int arg1, ...)
{
	FILE *file = stream;
	int temporary_buffer;
	int result;

	_lock_file(file);

	__try {

		temporary_buffer = _stbuf(file);
		result = _output(file, format, (char *)&arg1);
		_ftbuf(temporary_buffer, file);

	}
	__finally {
		_unlock_file(file);
	}

	return result;
}
