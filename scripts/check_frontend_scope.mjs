// Check browser modules for undeclared references (syntax checking alone misses these).
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
const deps=resolve(process.argv[2]||'.');
const require=createRequire(resolve(deps,'package.json'));
const {ESLint}=require('eslint');
const globals=require('globals');
const eslint=new ESLint({
  overrideConfigFile:true,
  overrideConfig:[{
    files:['assets/**/*.{js,mjs}'],
    languageOptions:{ecmaVersion:'latest',sourceType:'module',globals:globals.browser},
    rules:{'no-undef':'error'}
  }]
});
const results=await eslint.lintFiles(['assets/**/*.{js,mjs}']);
const formatter=await eslint.loadFormatter('stylish');
const output=formatter.format(results);
if(output)console.log(output);
console.log('Checked browser scope in '+results.length+' asset files.');
if(results.some(r=>r.errorCount))process.exitCode=1;
