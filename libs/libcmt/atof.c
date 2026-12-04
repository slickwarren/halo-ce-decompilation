/*
ATOF.C

symbols in this file:
	_atof (.text, 0x5c)
*/

/* ---------- constants */

enum
{
	_character_space = 8
};

/* ---------- structures */

struct float_input_result
{
	int flags;
	int byte_count;
	long integer_value;
	double double_value;
};

/* ---------- external data */

extern int __mb_cur_max;
extern unsigned short *_pctype;

/* ---------- external code */

int __cdecl _isctype(
	int character,
	int character_type);

unsigned int __cdecl strlen(
	char const *string);
#pragma intrinsic(strlen)

struct float_input_result * __cdecl _fltin2(
	struct float_input_result *result,
	char const *string,
	int length,
	int scale,
	int radix);

/* ---------- public code */

double __cdecl atof(
	char const *string)
{
	struct float_input_result result;

	while (__mb_cur_max > 1 ?
		_isctype((unsigned char)*string, _character_space) :
		(_pctype[(unsigned char)*string] & _character_space))
	{
		++string;
	}

	return _fltin2(&result, string, strlen(string), 0, 0)->double_value;
}
