from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from myapp.models import *
from myapp.utils.utils import *
from myapp.utils.sqlite_connector import *
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import logout
from django.contrib import messages
from django.shortcuts import redirect
from myapp.utils.decorators import *
from myapp.utils.directories import *
from myapp.utils.api_utils import *
from myapp.utils.pdf_export import build_result_pdf, pdf_filename
from myapp.utils import query_access
from myapp.utils import saved_queries
from html import escape
import re
import sqlite3
import os



def viewer_suffix(request) -> str:
    """The db-user short name whose queries are shown ('' = all queries).

    While a group admin reviews a db-user, that db-user's name; otherwise the own one.
    """
    return getattr(request.user, 'review_as_db_user', '') or get_user_suffix(request.user.username)


@login_required
def user_functions(request):
    dir = get_user_directory(request.user.username)
    suffix = viewer_suffix(request)
    sql_files = saved_queries.list_for_viewer(dir, suffix)  # db-admin: everything, db-user: what was released

    context = {'data': {}}
    for file in sql_files:
        category, label = query_access.split_category(file)  # the category is the heading (issue #161)
        context['data'].setdefault(category, []).append({'file': file, 'name': label})
        
    return render(request, 'user_functions.html', context)


@login_required
def user_functions_execute(request):    
    error = ''
    result = []
    columns = []

    try:
        # Get the list of tables in the database
        sqlfile = request.GET.get("file")

        # If no SQL file was specified, return a clear error instead of causing an UnboundLocalError.
        if not sqlfile:
            return HttpResponse("No SQL file specified.", status=400)
        if sqlfile is not None and sqlfile != '':
            dir = get_user_directory(request.user.username)
            suffix = viewer_suffix(request)
            try:
                query_access.check_name(sqlfile)
            except ValueError:
                return HttpResponse("Ungültiger Abfragename.", status=400)
            if not saved_queries.may_see(dir, suffix, sqlfile):
                logout(request)
                messages.error(request, 'Du hast versucht auf eine SQL-Abfrage zuzugreifen, auf die du nicht zugreifen darfst. Du wurdest aus Sicherheitsgründen abgemeldet.')
                return redirect('login')
            
            sql = saved_queries.read_query(dir, sqlfile)

            try:
                sql, inputs, dropdowns = saved_queries.prepare_query(sql, request.user.username)
            except (*saved_queries.SUBQUERY_ERRORS, sqlite3.Error) as e:  # broken <<subquery>> or dropdown SQL
                print(f"{type(e).__name__} while preparing the query: {e}")
                message = str(e) if isinstance(e, sqlite3.Error) else subquery_error_message(e)
                return render_user_fun_exec(request, escape(sql).replace("\n", "<br>"), [], sqlfile, [], message, [], [])

            if request.method == 'POST' or len(inputs)+len(dropdowns) == 0:
                # inpVals: raw submitted values for repopulating the form; they are also the values for the SQL
                inpVals = {inp: request.POST.get(f'input_{inp}', '') for inp in inputs}
                for drop in dropdowns:
                    inpVals[drop['name']] = request.POST.get(f'dropdown_{drop["name"]}', '')
                sql, columns, result, error = saved_queries.run_prepared(sql, inpVals, request.user.username)
            sql = escape(sql).replace("\n", "<br>")
        export = request.POST.get('export') or request.GET.get('export')
        return render_user_fun_exec(request, sql, inputs, sqlfile, result, error, columns, dropdowns, inpVals if 'inpVals' in locals() else {}, export)
    except Exception as e:
        error = str(e)
        response = HttpResponse(error, content_type='text/plain')
        response.status_code = 500
        return response


def render_user_fun_exec(request, sql, inputs, sqlfile, result, error, columns, dropdowns, inpVals=None, export=None):
    result = remove_nones_from_sqlresult(result)
    title = sqlfile
    if export == 'pdf' and columns and not error:
        response = HttpResponse(build_result_pdf(title, columns, result), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{pdf_filename(title)}"'
        return response
    return render(request, 'user_functions_execute.html', {
        'inputs': inputs,
        'dropdowns': dropdowns,
        'query': sql,
        'title': title,
        'result': result,
        'error': error,
        'columns': columns,
        'inpVals': inpVals or {},
    })
